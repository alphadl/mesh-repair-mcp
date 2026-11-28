"""Native adapter contracts; real geometry tests skip without optional kernels.

Wrapper unit tests do not claim to exercise MeshLib or pymeshutils geometry.
"""

from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

import numpy as np

from mesh_repair_advanced.models import BackendUnavailable, MeshData
from mesh_repair_advanced.backends.native import NativeBackend

import mesh_repair_advanced

ROOT = Path(mesh_repair_advanced.__file__).resolve().parents[1]


def tetra(offset=0.0, open_top=False):
    vertices = np.array(
        [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]
    )
    vertices[:, 0] += offset
    faces = np.array([[0, 2, 1], [0, 1, 3], [0, 3, 2], [1, 2, 3]])
    return MeshData(vertices, faces[:3] if open_top else faces)


class NativeContractTests(unittest.TestCase):
    def test_rejects_controls_it_cannot_honor(self):
        cases = [
            ("fill_holes", {"max_edges": 4}),
            ("voxel_remesh", {"voxel_size": 0.01}),
            ("fix_self_intersections", {"iterations": 4}),
            ("fix_self_intersections", {"strength": 0.2}),
            ("fix_self_intersections", {"max_rounds": 5}),
            ("orient", {"unexpected": True}),
        ]
        for action, params in cases:
            with (
                self.subTest(action=action, parameters=params),
                self.assertRaises(ValueError),
            ):
                NativeBackend.validate_parameters(action, params)

    def test_all_holes_and_voxel_budget_are_explicit_supported_controls(self):
        self.assertEqual(
            NativeBackend.validate_parameters("fill_holes", {"max_edges": 0}),
            {"max_edges": 0},
        )
        self.assertEqual(
            NativeBackend.validate_parameters(
                "voxel_remesh", {"max_voxel_num": 125000}
            ),
            {"max_voxel_num": 125000},
        )

    def test_native_diagnostic_marks_a_performed_check(self):
        # Only adapter semantics are mocked, not geometric correctness.
        backend = NativeBackend.__new__(NativeBackend)
        info = SimpleNamespace(
            components_sizes=[4],
            boundary_edges_num=0,
            non_manifold_edges_num=0,
            non_manifold_vertices_num=0,
            is_orientable=True,
        )
        backend.ops = SimpleNamespace(
            _make_topo_mesh=Mock(
                return_value=SimpleNamespace(get_topo_info=lambda: info)
            )
        )
        backend.detect = SimpleNamespace(is_self_intersected=Mock(return_value=False))
        report = backend.inspect(tetra())
        self.assertIs(report["self_intersection_verified"], True)
        self.assertIs(report["self_intersection"], False)
        self.assertEqual(report["self_intersection_check"], "pymeshutils.native")
        self.assertFalse(
            any("NumPy does not check" in x for x in report["limitations"])
        )

    def test_dirty_diagnostic_does_not_call_unsafe_native_builder(self):
        backend = NativeBackend.__new__(NativeBackend)
        backend.ops = SimpleNamespace(
            _make_topo_mesh=Mock(side_effect=AssertionError("must not call"))
        )
        mesh = tetra()
        mesh.faces = np.concatenate([mesh.faces, mesh.faces[:1]])
        report = backend.inspect(mesh)
        self.assertEqual(report["duplicate_faces"], 1)
        self.assertIs(report["self_intersection"], None)
        self.assertIs(report["self_intersection_verified"], False)

    def test_failed_native_diagnostic_is_unknown_not_no_intersections(self):
        backend = NativeBackend.__new__(NativeBackend)
        backend.ops = SimpleNamespace(
            _make_topo_mesh=Mock(side_effect=ValueError("invalid native input"))
        )
        report = backend.inspect(tetra())
        self.assertIs(report["self_intersection"], None)
        self.assertFalse(report["self_intersection_verified"])
        self.assertIn("could not complete", report["limitations"][0])

    def test_extracted_legacy_helpers_are_reexported(self):
        legacy = ast.parse((ROOT / "pipeline.py").read_text())
        imports = next(
            n
            for n in legacy.body
            if isinstance(n, ast.ImportFrom)
            and n.module == "mesh_repair_advanced.backends.native_ops"
        )
        exports = {n.name for n in imports.names}
        self.assertTrue(
            {
                "_fill_all_holes",
                "_repair_self_intersections",
                "_repair_component_robust",
            }
            <= exports
        )
        helpers = ast.parse(
            (ROOT / "mesh_repair_advanced/backends/native_ops.py").read_text()
        )
        for node in helpers.body:
            if isinstance(node, ast.FunctionDef) and node.name in {
                "_fill_all_holes",
                "_repair_self_intersections",
                "_repair_component_robust",
            }:
                defaults = dict(
                    zip((a.arg for a in node.args.kwonlyargs), node.args.kw_defaults)
                )
                self.assertIs(defaults["keep_largest"].value, True)

    def test_legacy_auto_fallback_inspects_robust_result(self):
        legacy = ast.parse((ROOT / "pipeline.py").read_text())
        entry = next(
            n
            for n in legacy.body
            if isinstance(n, ast.FunctionDef) and n.name == "pipeline"
        )
        calls = [
            n.func.id
            for n in ast.walk(entry)
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
        ]
        self.assertNotIn("_healthy_component_inspection", calls)
        self.assertGreaterEqual(calls.count("_inspect_component_output"), 2)

    def test_largest_component_filter_is_guarded_in_extracted_helpers(self):
        helpers = ast.parse(
            (ROOT / "mesh_repair_advanced/backends/native_ops.py").read_text()
        )
        for node in helpers.body:
            if not isinstance(node, ast.FunctionDef) or node.name not in {
                "_fill_all_holes",
                "_repair_self_intersections",
                "_repair_component_robust",
            }:
                continue
            parents = {
                child: parent
                for parent in ast.walk(node)
                for child in ast.iter_child_nodes(parent)
            }
            calls = [
                n
                for n in ast.walk(node)
                if isinstance(n, ast.Call)
                and isinstance(n.func, ast.Name)
                and n.func.id == "_keep_largest_meshlib_component"
            ]
            self.assertTrue(calls)
            for call in calls:
                cursor, guarded = call, False
                while cursor in parents:
                    cursor = parents[cursor]
                    if isinstance(cursor, (ast.If, ast.IfExp)) and isinstance(
                        cursor.test, ast.Name
                    ):
                        guarded |= cursor.test.id == "keep_largest"
                self.assertTrue(guarded, node.name)


class NativeGeometryIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            cls.backend = NativeBackend()
        except BackendUnavailable as exc:
            raise unittest.SkipTest(str(exc))

    def test_closed_tetra_native_diagnostic(self):
        mesh = tetra()
        before = mesh.fingerprint()
        report = self.backend.inspect(mesh)
        self.assertTrue(report["is_manifold"])
        self.assertTrue(report["is_closed"])
        self.assertFalse(report["self_intersection"])
        self.assertTrue(report["self_intersection_verified"])
        self.assertEqual(before, mesh.fingerprint())

    def test_fill_preserves_two_disconnected_components(self):
        a, b = tetra(open_top=True), tetra(offset=3.0, open_top=True)
        mesh = MeshData(
            np.concatenate([a.vertices, b.vertices]),
            np.concatenate([a.faces, b.faces + len(a.vertices)]),
        )
        source = mesh.fingerprint()
        result = self.backend.apply(mesh, "fill_holes", {"max_edges": 0})
        report = self.backend.inspect(result)
        self.assertEqual(report["num_components"], 2)
        self.assertTrue(report["is_closed"])
        self.assertEqual(source, mesh.fingerprint())


if __name__ == "__main__":
    unittest.main()
