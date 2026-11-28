"""Real geometry tests for local refinement/projection/bounded slab correction."""

from __future__ import annotations
import importlib.util
import json
import io
import zipfile
from pathlib import Path
import sys
import tempfile
import unittest

HAS_BPY = importlib.util.find_spec("bpy") is not None
if HAS_BPY:
    import bpy, bmesh, numpy as np
    from mesh_repair_advanced import MeshData, RepairPolicy, RepairSession
    from mesh_repair_advanced.backends.remeshing import execute
    from mesh_repair_advanced.backends.numpy_backend import NumpyBackend


@unittest.skipUnless(HAS_BPY, "requires Blender Python")
class RemeshingTests(unittest.TestCase):
    def setUp(self):
        self.objects = set(bpy.data.objects)
        self.meshes = set(bpy.data.meshes)
        self.temp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.assertEqual(set(bpy.data.objects), self.objects)
        self.assertEqual(set(bpy.data.meshes), self.meshes)
        self.temp.cleanup()

    def grid(self, n=6):
        vertices = np.array(
            [[float(x), float(y), 0] for y in range(n) for x in range(n)]
        )
        faces = []
        for y in range(n - 1):
            for x in range(n - 1):
                a = y * n + x
                b = a + 1
                c = a + n
                d = c + 1
                faces.extend([[a, b, d], [a, d, c]])
        return MeshData(vertices, np.array(faces))

    def slab(self):
        bm = bmesh.new()
        bmesh.ops.create_cube(bm, size=2)
        bmesh.ops.triangulate(bm, faces=list(bm.faces))
        bm.verts.index_update()
        v = np.array([vertex.co[:] for vertex in bm.verts])
        v[:, 2] *= 0.05
        f = np.array([[vertex.index for vertex in face.verts] for face in bm.faces])
        bm.free()
        return MeshData(v, f)

    def all_vertices(self, mesh):
        return {"vertex_indices": list(range(len(mesh.vertices)))}

    def reference(self, mesh):
        path = Path(self.temp.name) / "reference.npz"
        np.savez(
            path,
            vertices=mesh.vertices,
            faces=mesh.faces,
            metadata_json=json.dumps(mesh.metadata),
        )
        return str(path)

    def test_adaptive_refinement_is_real_and_boundary_fixed(self):
        mesh = self.grid()
        before = mesh.vertices.copy()
        result = execute(
            mesh,
            "remesh_region",
            {
                "region": self.all_vertices(mesh),
                "target_edge_length": 0.6,
                "iterations": 2,
            },
        )
        self.assertGreater(len(result.vertices), len(mesh.vertices))
        self.assertGreater(len(result.faces), len(mesh.faces))
        boundary = np.where(
            (before[:, 0] == 0)
            | (before[:, 0] == 5)
            | (before[:, 1] == 0)
            | (before[:, 1] == 5)
        )[0]
        np.testing.assert_array_equal(result.vertices[boundary], before[boundary])
        np.testing.assert_array_equal(mesh.vertices, before)
        self.assertLess(float(np.abs(result.vertices[:, 2]).max()), 1e-7)
        self.assertFalse(
            result.metadata["blender_operation"]["full_isotropic_remeshing"]
        )
        self.assertFalse(result.metadata["topology_preserved"])

    def test_region_refinement_keeps_outside_vertices_and_faces(self):
        mesh = self.grid(8)
        before = mesh.vertices.copy()
        selected = np.where(
            (before[:, 0] >= 1)
            & (before[:, 0] <= 6)
            & (before[:, 1] >= 1)
            & (before[:, 1] <= 6)
        )[0]
        outside = np.setdiff1d(np.arange(len(before)), selected)
        result = execute(
            mesh,
            "remesh_region",
            {
                "region": {"vertex_indices": selected.tolist()},
                "target_edge_length": 0.7,
            },
        )
        self.assertGreater(len(result.faces), len(mesh.faces))
        np.testing.assert_array_equal(result.vertices[outside], before[outside])
        oldfaces = {
            tuple(sorted(f)) for f in mesh.faces if not np.all(np.isin(f, selected))
        }
        newfaces = {tuple(sorted(f)) for f in result.faces}
        self.assertTrue(oldfaces.issubset(newfaces))

    def test_cube_sharp_features_are_not_rounded(self):
        mesh = self.slab()
        result = execute(
            mesh,
            "remesh_region",
            {"region": {"component": 0}, "target_edge_length": 0.1},
        )
        np.testing.assert_array_equal(result.vertices, mesh.vertices)
        self.assertTrue(result.metadata["topology_preserved"])

    def test_optional_short_edge_collapse_preserves_planar_surface_and_boundary(self):
        source = self.grid(6)
        source.vertices[15, 0] -= 0.66
        fingerprint = source.fingerprint()
        params = {"region": {"component": 0}, "target_edge_length": 2.0}
        baseline = execute(source, "remesh_region", params)
        session = RepairSession(
            source,
            backend="blender",
            policy=RepairPolicy(
                allow_topology_change=True,
                allow_shape_edit=True,
            ),
        )
        action = session.apply("remesh_region", params | {"max_edge_edits": 1})
        self.assertEqual(action["status"], "accepted", action)
        result = session.mesh
        record = result.metadata["blender_operation"]["planar_edge_edits"]
        self.assertEqual([e["kind"] for e in record["edits"]], ["collapse"])
        (dropped,) = record["removed_vertex_indices_before_compaction"]
        self.assertEqual(len(result.faces), len(baseline.faces) - 2)
        self.assertEqual(len(result.vertices), len(baseline.vertices) - 1)
        np.testing.assert_array_equal(
            result.vertices, np.delete(baseline.vertices, dropped, axis=0)
        )
        rim = [
            i
            for i, (x, y, _) in enumerate(source.vertices)
            if x in (0, 5) or y in (0, 5)
        ]
        self.assertNotIn(dropped, rim)
        compact_rim = [i - int(i > dropped) for i in rim]
        np.testing.assert_array_equal(
            result.vertices[compact_rim], source.vertices[rim]
        )
        before, after = NumpyBackend().inspect(baseline), NumpyBackend().inspect(result)
        for key in (
            "boundary_edges",
            "num_components",
            "non_manifold_edges",
            "duplicate_faces",
        ):
            self.assertEqual(after[key], before[key], key)
        self.assertEqual(len(np.unique(result.faces)), len(result.vertices))
        tri = result.vertices[result.faces]
        normals = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
        self.assertTrue(np.all(normals[:, 2] > 0))
        self.assertAlmostEqual(normals[:, 2].sum() / 2, 25.0)
        self.assertEqual(source.fingerprint(), fingerprint)

    def test_optional_flip_replaces_diagonal_and_improves_worst_triangle(self):
        source = self.grid(8)
        source.vertices[19, 0] -= 0.66
        source.vertices[27, :2] += [0.14, -0.13]
        params = {"region": {"component": 0}, "target_edge_length": 1.42}
        before = execute(source, "remesh_region", params)
        result = execute(source, "remesh_region", params | {"max_edge_edits": 12})
        edits = result.metadata["blender_operation"]["planar_edge_edits"]
        self.assertLessEqual(len(edits["edits"]), 12)
        self.assertLessEqual(edits["candidate_checks"], edits["max_candidate_checks"])
        flips = [edit for edit in edits["edits"] if edit["kind"] == "flip"]
        self.assertTrue(flips)
        removed = edits["removed_vertex_indices_before_compaction"]

        def compact(index):
            return index - sum(i < index for i in removed)

        def min_quality(mesh, edge):
            a, b = edge
            incident = mesh.faces[[a in f and b in f for f in mesh.faces]]
            self.assertEqual(len(incident), 2)
            scores = []
            for triangle in mesh.vertices[incident]:
                u, v, w = (
                    triangle[1] - triangle[0],
                    triangle[2] - triangle[1],
                    triangle[0] - triangle[2],
                )
                scores.append(
                    2
                    * np.sqrt(3)
                    * np.linalg.norm(np.cross(u, -w))
                    / (u @ u + v @ v + w @ w)
                )
            return min(scores)

        for flip in flips:
            previous = min_quality(before, flip["edge"])
            after = min_quality(result, [compact(i) for i in flip["opposite_edge"]])
            self.assertGreater(after, previous)
            self.assertAlmostEqual(flip["minimum_quality_after"], after)
            old_a, old_b = map(compact, flip["edge"])
            self.assertFalse(
                any(old_a in face and old_b in face for face in result.faces)
            )

    def test_optional_edits_freeze_region_rim_outside_faces_and_sharp_features(self):
        source = self.grid(8)
        source.vertices[19, 0] -= 0.66
        subset = {
            i
            for i, (x, y, _) in enumerate(source.vertices)
            if 1 <= x <= 6 and 1 <= y <= 6
        }
        result = execute(
            source,
            "remesh_region",
            {
                "region": {"vertex_indices": sorted(subset)},
                "target_edge_length": 2.0,
                "max_edge_edits": 3,
            },
        )
        edits = result.metadata["blender_operation"]["planar_edge_edits"]
        self.assertTrue(edits["edits"])
        dropped = edits["removed_vertex_indices_before_compaction"]

        def compact(i):
            self.assertNotIn(i, dropped)
            return i - sum(j < i for j in dropped)

        new_faces = set(map(tuple, result.faces))
        for face in source.faces:
            if not set(face) <= subset:
                mapped = tuple(map(compact, face))
                self.assertIn(mapped, new_faces)
                np.testing.assert_array_equal(
                    result.vertices[list(mapped)], source.vertices[face]
                )
        slab = self.slab()
        sharp = execute(
            slab,
            "remesh_region",
            {
                "region": {"component": 0},
                "target_edge_length": 5,
                "max_edge_edits": 128,
            },
        )
        self.assertEqual(sharp.fingerprint(), slab.fingerprint())
        self.assertEqual(
            sharp.metadata["blender_operation"]["planar_edge_edits"]["edits"], []
        )

    def test_optional_edits_budget_validation_and_default_compatibility(self):
        from mesh_repair_advanced.operations import validate_operation

        mesh = self.grid()
        params = {"region": {"component": 0}, "target_edge_length": 1.42}
        for budget in [True, -1, 129, 1.5]:
            with self.subTest(budget=budget), self.assertRaises(ValueError):
                validate_operation("remesh_region", params | {"max_edge_edits": budget})
            with self.assertRaises(ValueError):
                execute(mesh, "remesh_region", params | {"max_edge_edits": budget})
        old = execute(mesh, "remesh_region", params)
        explicit = execute(mesh, "remesh_region", params | {"max_edge_edits": 0})
        self.assertEqual(old.fingerprint(), explicit.fingerprint())
        self.assertEqual(old.metadata, explicit.metadata)

    def test_projection_moves_only_selected_vertices_and_records_reference(self):
        reference = self.grid()
        mesh = reference.copy()
        mesh.vertices[:, 2] = 0.1
        result = execute(
            mesh,
            "project_to_reference",
            {
                "region": {"vertex_indices": [14, 15]},
                "reference_path": self.reference(reference),
                "max_distance": 0.2,
                "blend": 0.5,
            },
        )
        self.assertAlmostEqual(float(result.vertices[14, 2]), 0.05, places=6)
        outside = np.setdiff1d(np.arange(len(mesh.vertices)), [14, 15])
        np.testing.assert_array_equal(result.vertices[outside], mesh.vertices[outside])
        self.assertEqual(
            result.metadata["blender_operation"]["reference_fingerprint"],
            reference.fingerprint(),
        )
        self.assertTrue(result.metadata["topology_preserved"])

    def test_projection_rejects_distance_and_pickle_and_relative_paths(self):
        reference = self.grid()
        mesh = reference.copy()
        mesh.vertices[:, 2] = 0.5
        params = {
            "region": {"vertex_indices": [14]},
            "reference_path": self.reference(reference),
            "max_distance": 0.1,
        }
        with self.assertRaisesRegex(ValueError, "exceeds max_distance"):
            execute(mesh, "project_to_reference", params)
        params["reference_path"] = "relative.npz"
        with self.assertRaisesRegex(ValueError, "absolute"):
            execute(mesh, "project_to_reference", params)
        path = Path(self.temp.name) / "object.npz"
        np.savez(
            path,
            vertices=np.array([object()], dtype=object),
            faces=np.array([[0, 0, 0]]),
        )
        params["reference_path"] = str(path)
        with self.assertRaises(ValueError):
            execute(mesh, "project_to_reference", params)
        np.testing.assert_array_equal(
            mesh.vertices[:, 2], np.full(len(mesh.vertices), 0.5)
        )

    def test_reference_header_cannot_request_unbounded_allocation(self):
        mesh = self.grid()
        path = Path(self.temp.name) / "oversize.npz"
        header = io.BytesIO()
        np.lib.format.write_array_header_1_0(
            header, {"descr": "<f8", "fortran_order": False, "shape": (10**12, 3)}
        )
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("vertices.npy", header.getvalue())
        with self.assertRaisesRegex(ValueError, "resource limits"):
            execute(
                mesh,
                "project_to_reference",
                {
                    "region": {"component": 0},
                    "reference_path": str(path),
                    "max_distance": 1,
                },
            )

    def test_thin_slab_symmetric_correction_meets_sampled_target(self):
        mesh = self.slab()
        result = execute(
            mesh,
            "repair_thin_walls",
            {
                "region": {"component": 0},
                "min_thickness": 0.2,
                "max_displacement": 0.06,
            },
        )
        self.assertAlmostEqual(float(np.ptp(result.vertices[:, 2])), 0.2, places=4)
        self.assertTrue(NumpyBackend().inspect(result)["is_closed"])
        self.assertLessEqual(
            float(np.linalg.norm(result.vertices - mesh.vertices, axis=1).max()), 0.06
        )
        self.assertGreaterEqual(
            result.metadata["blender_operation"]["minimum_sampled_thickness_after"],
            0.2 - 1e-5,
        )
        np.testing.assert_array_equal(result.faces, mesh.faces)

    def test_thin_slab_one_sided_correction_freezes_opposite_wall(self):
        mesh = self.slab()
        top = np.where(mesh.vertices[:, 2] > 0)[0]
        bottom = np.where(mesh.vertices[:, 2] < 0)[0]
        result = execute(
            mesh,
            "repair_thin_walls",
            {
                "region": {"vertex_indices": top.tolist()},
                "min_thickness": 0.2,
                "max_displacement": 0.11,
            },
        )
        np.testing.assert_array_equal(result.vertices[bottom], mesh.vertices[bottom])
        self.assertAlmostEqual(float(np.ptp(result.vertices[:, 2])), 0.2, places=4)

    def test_thin_wall_open_sheet_and_insufficient_budget_refused(self):
        mesh = self.grid()
        with self.assertRaisesRegex(ValueError, "closed"):
            execute(
                mesh,
                "repair_thin_walls",
                {
                    "region": {"component": 0},
                    "min_thickness": 0.2,
                    "max_displacement": 0.1,
                },
            )
        mesh = self.slab()
        before = mesh.fingerprint()
        with self.assertRaisesRegex(ValueError, "max_displacement"):
            execute(
                mesh,
                "repair_thin_walls",
                {
                    "region": {"component": 0},
                    "min_thickness": 0.2,
                    "max_displacement": 0.01,
                },
            )
        self.assertEqual(mesh.fingerprint(), before)

    def test_parameters_are_required_strict_and_bounded(self):
        mesh = self.grid()
        bad = [
            {},
            {"region": {"component": 0}, "target_edge_length": 0.1, "iterations": 6},
            {"region": {"component": 0}, "target_edge_length": float("nan")},
            {
                "region": {"component": 0},
                "target_edge_length": 0.1,
                "preserve_boundary": 1,
            },
        ]
        for params in bad:
            with self.subTest(params=params), self.assertRaises(ValueError):
                execute(mesh, "remesh_region", params)


if __name__ == "__main__":
    result = unittest.TextTestRunner(verbosity=2).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(RemeshingTests)
    )
    if not result.wasSuccessful():
        raise SystemExit(1)
