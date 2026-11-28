"""Real Blender geometry tests for expanded primitives; no user files or scene edits."""

from __future__ import annotations
import importlib.util
from pathlib import Path
import sys
import unittest

HAS_BPY = importlib.util.find_spec("bpy") is not None
if HAS_BPY:
    import bpy, bmesh, numpy as np
    from mesh_repair_advanced import MeshData
    from mesh_repair_advanced.backends.blender import BlenderBackend
    from mesh_repair_advanced.backends.numpy_backend import NumpyBackend
    from mesh_repair_advanced.operations import operation_specs, validate_operation


@unittest.skipUnless(HAS_BPY, "requires actual Blender Python")
class PrimitiveTests(unittest.TestCase):
    def setUp(self):
        self.backend = BlenderBackend()
        self.objects = set(bpy.data.objects)
        self.meshes = set(bpy.data.meshes)

    def tearDown(self):
        self.assertEqual(
            set(bpy.data.objects), self.objects, "Temporary objects leaked"
        )
        self.assertEqual(set(bpy.data.meshes), self.meshes, "Temporary meshes leaked")

    def cube(self, offset=(0, 0, 0)):
        bm = bmesh.new()
        bmesh.ops.create_cube(bm, size=2)
        bmesh.ops.triangulate(bm, faces=list(bm.faces))
        bm.verts.index_update()
        vertices = np.asarray([v.co[:] for v in bm.verts], dtype=float) + offset
        faces = np.asarray(
            [[v.index for v in f.verts] for f in bm.faces], dtype=np.int64
        )
        bm.free()
        return MeshData(vertices, faces)

    def sphere(self):
        bm = bmesh.new()
        bmesh.ops.create_uvsphere(bm, u_segments=16, v_segments=8, radius=2)
        bmesh.ops.triangulate(bm, faces=list(bm.faces))
        bm.verts.index_update()
        vertices = np.asarray([v.co[:] for v in bm.verts], dtype=float)
        faces = np.asarray(
            [[v.index for v in f.verts] for f in bm.faces], dtype=np.int64
        )
        bm.free()
        return MeshData(vertices, faces)

    def join(self, a, b):
        return MeshData(
            np.concatenate([a.vertices, b.vertices]),
            np.concatenate([a.faces, b.faces + len(a.vertices)]),
        )

    def test_smooth_region_preserves_all_outside_positions(self):
        mesh = self.cube()
        before = mesh.vertices.copy()
        candidate = self.backend.apply(
            mesh,
            "smooth_region",
            {"region": {"vertex_indices": [0]}, "iterations": 3, "strength": 0.3},
        )
        np.testing.assert_array_equal(candidate.vertices[1:], before[1:])
        self.assertFalse(np.array_equal(candidate.vertices[0], before[0]))
        np.testing.assert_array_equal(mesh.vertices, before)
        self.assertTrue(candidate.metadata["topology_preserved"])

    def test_orient_does_not_quantize_high_precision_positions(self):
        mesh = self.cube()
        mesh.vertices += np.array([1e6 + 0.123456789, 0.000000123456, 0])
        result = self.backend.apply(mesh, "orient", {})
        np.testing.assert_array_equal(result.vertices, mesh.vertices)

    def test_weld_explicit_selected_vertices(self):
        mesh = MeshData(
            np.array(
                [
                    [0.0, 0, 0],
                    [1, 0, 0],
                    [0, 1, 0],
                    [0.0001, 0, 0],
                    [1, 0, 0],
                    [0, -1, 0],
                ]
            ),
            np.array([[0, 1, 2], [3, 5, 4]]),
        )
        candidate = self.backend.apply(
            mesh,
            "weld_vertices",
            {"distance": 0.001, "region": {"vertex_indices": [0, 1, 2, 3, 4, 5]}},
        )
        self.assertEqual(len(candidate.vertices), 4)
        self.assertEqual(len(candidate.faces), 2)
        self.assertEqual(len(mesh.vertices), 6)
        self.assertFalse(candidate.metadata["topology_preserved"])

    def test_fill_region_does_not_close_an_unselected_opening(self):
        first = self.cube()
        second = self.cube((4, 0, 0))
        first.faces = first.faces[:-2]
        second.faces = second.faces[:-2]
        mesh = self.join(first, second)
        before = NumpyBackend().inspect(mesh)
        result = self.backend.apply(mesh, "fill_holes", {"region": {"component": 0}})
        report = NumpyBackend().inspect(result)
        self.assertEqual(report["boundary_edges"], before["boundary_edges"] // 2)
        np.testing.assert_array_equal(result.vertices, mesh.vertices)
        partial = self.backend.apply(
            mesh, "fill_holes", {"region": {"vertex_indices": [0]}}
        )
        self.assertEqual(len(partial.faces), len(mesh.faces))

    def test_remove_loose_keeps_all_surface_components(self):
        mesh = self.join(self.cube(), self.cube((4, 0, 0)))
        mesh.vertices = np.vstack([mesh.vertices, [[999.0, 0, 0]]])
        candidate = self.backend.apply(mesh, "remove_loose_geometry", {})
        self.assertEqual(len(candidate.vertices), 16)
        self.assertEqual(len(candidate.faces), 24)
        self.assertEqual(NumpyBackend().inspect(candidate)["num_components"], 2)

    def test_solidify_sheet_produces_closed_wall(self):
        mesh = MeshData(
            np.array([[-1.0, -1, 0], [1, -1, 0], [1, 1, 0], [-1, 1, 0]]),
            np.array([[0, 1, 2], [0, 2, 3]]),
        )
        result = self.backend.apply(mesh, "solidify", {"thickness": 0.2, "offset": 0})
        stats = NumpyBackend().inspect(result)
        self.assertTrue(stats["is_closed"])
        self.assertTrue(stats["is_manifold"])
        self.assertAlmostEqual(abs(stats["signed_volume"]), 0.8, places=5)
        np.testing.assert_array_equal(mesh.vertices[:, 2], np.zeros(4))

    def test_decimate_has_real_simplification_and_reports_achieved(self):
        mesh = self.sphere()
        result = self.backend.apply(
            mesh, "decimate", {"target_faces": len(mesh.faces) // 2}
        )
        self.assertGreater(len(result.faces), 0)
        self.assertLess(len(result.faces), len(mesh.faces))
        self.assertEqual(
            result.metadata["blender_operation"]["achieved_faces"], len(result.faces)
        )

    def test_boolean_union_merges_intersecting_closed_parts(self):
        mesh = self.join(self.cube(), self.cube((1, 0, 0)))
        result = self.backend.apply(mesh, "union_components", {})
        stats = NumpyBackend().inspect(result)
        self.assertTrue(stats["is_closed"])
        self.assertTrue(stats["is_manifold"])
        self.assertEqual(stats["num_components"], 1)
        self.assertAlmostEqual(stats["signed_volume"], 12, places=5)
        self.assertEqual(len(mesh.faces), 24)

    def test_remove_only_explicit_component(self):
        mesh = self.join(self.cube(), self.cube((4, 0, 0)))
        result = self.backend.apply(
            mesh, "remove_components", {"component_indices": [1]}
        )
        self.assertEqual(len(result.faces), 12)
        self.assertEqual(len(result.vertices), 8)
        self.assertLessEqual(float(result.vertices[:, 0].max()), 1)
        with self.assertRaises(ValueError):
            self.backend.apply(mesh, "remove_components", {"component_indices": [0, 1]})

    def test_dissolve_explicit_invalid_faces_without_losing_valid_surface(self):
        mesh = self.cube()
        mesh.faces = np.vstack([mesh.faces, mesh.faces[0], [[0, 0, 1]]])
        result = self.backend.apply(mesh, "dissolve_degenerate", {"distance": 0})
        self.assertEqual(len(result.faces), 12)
        self.assertTrue(NumpyBackend().inspect(result)["is_closed"])

    def test_split_nonmanifold_edge_retains_faces(self):
        mesh = MeshData(
            np.array([[0.0, 0, 0], [1, 0, 0], [0, 1, 0], [0, -1, 0], [0, 0, 1]]),
            np.array([[0, 1, 2], [1, 0, 3], [0, 1, 4]]),
        )
        result = self.backend.apply(mesh, "repair_non_manifold", {"strategy": "split"})
        stats = NumpyBackend().inspect(result)
        self.assertEqual(stats["non_manifold_edges"], 0)
        self.assertEqual(stats["non_manifold_vertices"], 0)
        self.assertEqual(len(result.faces), 3)
        self.assertGreater(stats["boundary_edges"], 0)

    def test_caps_and_parameter_constraints_are_explicit(self):
        caps = operation_specs(self.backend)
        self.assertIn("region", caps["smooth_region"]["parameters"]["required"])
        self.assertNotIn("region", caps["decimate"]["parameters"]["properties"])
        for operation, params in [
            ("decimate", {"ratio": 0.5, "target_faces": 12}),
            ("solidify", {"thickness": -1}),
            (
                "smooth_region",
                {"strength": float("nan"), "region": {"vertex_indices": [0]}},
            ),
            ("weld_vertices", {"distance": True}),
            ("remove_components", {"component_indices": [0, 0]}),
        ]:
            with self.subTest(operation=operation), self.assertRaises(ValueError):
                validate_operation(operation, params)


if __name__ == "__main__":
    result = unittest.TextTestRunner(verbosity=2).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(PrimitiveTests)
    )
    if not result.wasSuccessful():
        raise SystemExit(1)
