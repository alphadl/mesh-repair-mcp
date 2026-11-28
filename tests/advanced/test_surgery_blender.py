"""Actual Blender surgery tests, without opening or modifying user files."""

from __future__ import annotations
import importlib.util
from pathlib import Path
import sys, unittest

HAS_BPY = importlib.util.find_spec("bpy") is not None
if HAS_BPY:
    import bpy, bmesh, numpy as np
    from mesh_repair_advanced.models import MeshData
    from mesh_repair_advanced.backends.surgery import execute, ACTIONS
    from mesh_repair_advanced.backends.numpy_backend import NumpyBackend


@unittest.skipUnless(HAS_BPY, "requires Blender Python")
class SurgeryTests(unittest.TestCase):
    def setUp(self):
        self.objects = set(bpy.data.objects)
        self.meshes = set(bpy.data.meshes)

    def tearDown(self):
        self.assertEqual(set(bpy.data.objects), self.objects)
        self.assertEqual(set(bpy.data.meshes), self.meshes)

    def generated(self, kind="cube"):
        bm = bmesh.new()
        if kind == "cube":
            bmesh.ops.create_cube(bm, size=2)
        else:
            bmesh.ops.create_icosphere(bm, subdivisions=1, radius=2)
        bmesh.ops.triangulate(bm, faces=list(bm.faces))
        bm.verts.index_update()
        mesh = MeshData(
            np.asarray([v.co[:] for v in bm.verts], dtype=float),
            np.asarray([[v.index for v in f.verts] for f in bm.faces], dtype=np.int64),
        )
        bm.free()
        return mesh

    def edge_id(self, mesh, a, b):
        edges = sorted(
            {
                tuple(sorted((int(face[i]), int(face[(i + 1) % 3]))))
                for face in mesh.faces
                for i in range(3)
            }
        )
        return edges.index(tuple(sorted((a, b))))

    def cones(self, gap=0.2):
        ring = np.array([[1.0, 0, 0], [0, 1, 0], [-1, 0, 0], [0, -1, 0]])
        v = np.vstack([ring, [[0, 0, 1]], ring + [0, 0, -gap], [[0, 0, -gap - 1]]])
        f = []
        for i in range(4):
            j = (i + 1) % 4
            f.append([4, i, j])
            f.append([9, j + 5, i + 5])
        return MeshData(v, np.array(f, dtype=np.int64)), [0, 1, 2, 3], [5, 6, 7, 8]

    def test_delete_exact_faces_keeps_input_and_existing_vertex_precision(self):
        mesh = self.generated()
        mesh.vertices += 1e6 + 0.123456789
        source = mesh.fingerprint()
        result = execute(mesh, "delete_faces", {"region": {"face_indices": [0]}})
        self.assertEqual(len(result.faces), 11)
        np.testing.assert_array_equal(result.vertices, mesh.vertices)
        self.assertEqual(source, mesh.fingerprint())
        self.assertGreater(NumpyBackend().inspect(result)["boundary_edges"], 0)
        with self.assertRaises(ValueError):
            execute(mesh, "delete_faces", {"region": {"face_indices": list(range(12))}})

    def test_split_selected_edge_subdivides_without_tearing_surface(self):
        mesh = self.generated()
        source = mesh.fingerprint()
        result = execute(mesh, "split_edges", {"edge_indices": [0]})
        self.assertEqual(len(result.faces), len(mesh.faces) + 2)
        self.assertEqual(len(result.vertices), len(mesh.vertices) + 1)
        stats = NumpyBackend().inspect(result)
        self.assertTrue(stats["is_closed"])
        self.assertTrue(stats["is_manifold"])
        self.assertEqual(stats["num_components"], 1)
        self.assertAlmostEqual(stats["signed_volume"], 8.0, places=6)
        self.assertEqual(
            result.metadata["blender_operation"]["semantics"], "edge_subdivision"
        )
        self.assertEqual(source, mesh.fingerprint())

    def test_split_multiple_triangle_edges_has_one_midpoint_per_edge(self):
        mesh = MeshData(
            np.array([[0.0, 0, 0], [1, 0, 0], [0, 1, 0]]), np.array([[0, 1, 2]])
        )
        result = execute(mesh, "split_edges", {"edge_indices": [0, 1, 2]})
        self.assertEqual(len(result.vertices), 6)
        self.assertEqual(len(result.faces), 4)
        self.assertEqual(NumpyBackend().inspect(result)["boundary_edges"], 6)
        areas = (
            np.linalg.norm(
                np.cross(
                    result.vertices[result.faces[:, 1]]
                    - result.vertices[result.faces[:, 0]],
                    result.vertices[result.faces[:, 2]]
                    - result.vertices[result.faces[:, 0]],
                ),
                axis=1,
            )
            / 2
        )
        self.assertAlmostEqual(float(areas.sum()), 0.5, places=7)

    def test_subdivision_aligns_different_boundary_counts_for_bridging(self):
        mesh, a, b = self.cones()
        lower = execute(
            mesh, "split_edges", {"edge_indices": [self.edge_id(mesh, 5, 6)]}
        )
        lower_mid = int(
            np.where(np.all(lower.vertices == np.array([0.5, 0.5, -0.2]), axis=1))[0][0]
        )
        loop_b = [5, lower_mid, 6, 7, 8]
        self.assertEqual(NumpyBackend().inspect(lower)["boundary_edges"], 9)
        aligned = execute(
            lower, "split_edges", {"edge_indices": [self.edge_id(lower, 0, 1)]}
        )
        upper_mid = int(
            np.where(np.all(aligned.vertices == np.array([0.5, 0.5, 0]), axis=1))[0][0]
        )
        loop_a = [0, upper_mid, 1, 2, 3]
        self.assertEqual(NumpyBackend().inspect(aligned)["boundary_edges"], 10)
        bridged = execute(
            aligned, "bridge_boundaries", {"loop_a": loop_a, "loop_b": loop_b}
        )
        stats = NumpyBackend().inspect(bridged)
        self.assertTrue(stats["is_closed"])
        self.assertTrue(stats["is_manifold"])
        self.assertEqual(stats["num_components"], 1)

    def test_native_precision_failure_is_explicit_not_degenerate_geometry(self):
        mesh = self.generated()
        mesh.vertices += 1e10
        with self.assertRaisesRegex(ValueError, "precision"):
            execute(mesh, "split_edges", {"edge_indices": [0]})

    def test_collapse_legal_sphere_edge_preserves_closed_manifold(self):
        mesh = self.generated("sphere")
        source = mesh.fingerprint()
        result = execute(
            mesh, "collapse_edges", {"edge_indices": [0], "max_length": 3.0}
        )
        report = NumpyBackend().inspect(result)
        self.assertTrue(report["is_closed"])
        self.assertTrue(report["is_manifold"])
        self.assertEqual(len(result.faces), len(mesh.faces) - 2)
        self.assertEqual(source, mesh.fingerprint())

    def test_collapse_rejects_tetrahedron_face_loss_and_short_limit(self):
        mesh = MeshData(
            np.array([[0.0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]]),
            np.array([[0, 2, 1], [0, 1, 3], [0, 3, 2], [1, 2, 3]]),
        )
        with self.assertRaises(ValueError):
            execute(mesh, "collapse_edges", {"edge_indices": [0]})
        with self.assertRaisesRegex(ValueError, "max_length"):
            execute(
                self.generated("sphere"),
                "collapse_edges",
                {"edge_indices": [0], "max_length": 0.01},
            )

    def test_flip_legal_interior_diagonal(self):
        mesh = MeshData(
            np.array([[0.0, 0, 0], [2, 0, 0], [2, 1, 0], [0, 2, 0]]),
            np.array([[0, 1, 2], [0, 2, 3]]),
        )
        result = execute(
            mesh, "flip_edges", {"edge_indices": [self.edge_id(mesh, 0, 2)]}
        )
        edges = {
            tuple(sorted((int(f[i]), int(f[(i + 1) % 3]))))
            for f in result.faces
            for i in range(3)
        }
        self.assertIn((1, 3), edges)
        self.assertNotIn((0, 2), edges)
        np.testing.assert_array_equal(result.vertices, mesh.vertices)
        self.assertEqual(len(result.faces), 2)

    def test_flip_rejects_boundary_and_concave_patch(self):
        mesh = MeshData(
            np.array([[0.0, 0, 0], [2, 0, 0], [0.25, 0.25, 0], [0, 2, 0]]),
            np.array([[0, 1, 2], [0, 2, 3]]),
        )
        with self.assertRaisesRegex(ValueError, "interior"):
            execute(mesh, "flip_edges", {"edge_indices": [self.edge_id(mesh, 0, 1)]})
        with self.assertRaisesRegex(ValueError, "invert|concave"):
            execute(mesh, "flip_edges", {"edge_indices": [self.edge_id(mesh, 0, 2)]})

    def test_bisect_without_clear_preserves_closed_volume(self):
        mesh = self.generated()
        result = execute(
            mesh, "bisect_plane", {"plane_co": [0, 0, 0], "plane_no": [1, 0, 0]}
        )
        self.assertGreater(len(result.faces), len(mesh.faces))
        self.assertTrue(NumpyBackend().inspect(result)["is_closed"])
        self.assertAlmostEqual(
            NumpyBackend().inspect(result)["signed_volume"], 8.0, places=5
        )

    def test_bisect_clear_opens_surface_and_does_not_invent_cap(self):
        mesh = self.generated()
        result = execute(
            mesh,
            "bisect_plane",
            {"plane_co": [0, 0, 0], "plane_no": [1, 0, 0], "clear_outer": True},
        )
        self.assertLessEqual(
            float(result.vertices[result.faces.ravel(), 0].max()), 1e-6
        )
        self.assertGreater(NumpyBackend().inspect(result)["boundary_edges"], 0)
        self.assertFalse(result.metadata["blender_operation"]["cap_created"])
        with self.assertRaisesRegex(ValueError, "partial"):
            execute(
                mesh,
                "bisect_plane",
                {
                    "plane_co": [0, 0, 0],
                    "plane_no": [1, 0, 0],
                    "clear_outer": True,
                    "region": {"face_indices": [0]},
                },
            )

    def test_bridge_two_complete_oppositely_wound_loops(self):
        mesh, a, b = self.cones()
        result = execute(mesh, "bridge_boundaries", {"loop_a": a, "loop_b": b})
        report = NumpyBackend().inspect(result)
        self.assertTrue(report["is_closed"])
        self.assertTrue(report["is_manifold"])
        self.assertEqual(len(result.faces), len(mesh.faces) + 8)
        np.testing.assert_array_equal(result.vertices, mesh.vertices)

    def test_bridge_rejects_incomplete_or_wrongly_ordered_loop(self):
        mesh, a, b = self.cones()
        for params in (
            {"loop_a": a[:3], "loop_b": b[:3]},
            {"loop_a": a, "loop_b": b[::-1]},
        ):
            with self.assertRaises(ValueError):
                execute(mesh, "bridge_boundaries", params)

    def test_stitch_is_explicit_one_to_one_and_preserves_faces(self):
        mesh, a, b = self.cones(0.01)
        source = mesh.fingerprint()
        result = execute(
            mesh, "stitch_boundaries", {"loop_a": a, "loop_b": b, "max_distance": 0.02}
        )
        report = NumpyBackend().inspect(result)
        self.assertTrue(report["is_closed"])
        self.assertTrue(report["is_manifold"])
        self.assertEqual(len(result.faces), len(mesh.faces))
        self.assertEqual(len(result.vertices), len(mesh.vertices) - 4)
        self.assertEqual(source, mesh.fingerprint())
        with self.assertRaisesRegex(ValueError, "max_distance"):
            execute(
                mesh,
                "stitch_boundaries",
                {"loop_a": a, "loop_b": b, "max_distance": 0.001},
            )

    def test_stitch_refuses_duplicate_face_deletion(self):
        mesh = MeshData(
            np.array(
                [
                    [0.0, 0, 0],
                    [1, 0, 0],
                    [0, 1, 0],
                    [0, 0, 0.001],
                    [1, 0, 0.001],
                    [0, 1, 0.001],
                ]
            ),
            np.array([[0, 1, 2], [3, 5, 4]]),
        )
        with self.assertRaises(ValueError):
            execute(
                mesh,
                "stitch_boundaries",
                {"loop_a": [0, 1, 2], "loop_b": [3, 4, 5], "max_distance": 0.01},
            )

    def test_fill_patch_closes_only_explicit_complete_boundary(self):
        mesh = self.generated()
        open_mesh = execute(mesh, "delete_faces", {"region": {"face_indices": [0]}})
        # The deleted face's boundary loop is explicitly supplied; direction is
        # inferred only to oppose the existing adjacent face winding.
        loop = [int(i) for i in mesh.faces[0]]
        result = execute(open_mesh, "fill_patch", {"loop": loop})
        self.assertTrue(NumpyBackend().inspect(result)["is_closed"])
        self.assertEqual(len(result.faces), 12)
        np.testing.assert_array_equal(result.vertices, mesh.vertices)

    def test_fill_patch_fairs_only_new_interior_vertices(self):
        mesh, a, b = self.cones()
        result = execute(mesh, "fill_patch", {"loop": a, "fair_iterations": 2})
        self.assertGreater(len(result.vertices), len(mesh.vertices))
        np.testing.assert_array_equal(
            result.vertices[: len(mesh.vertices)], mesh.vertices
        )
        self.assertEqual(result.metadata["blender_operation"]["fair_iterations"], 2)

    def test_strict_parameters_and_indices_do_not_change_source(self):
        mesh = self.generated()
        source = mesh.fingerprint()
        cases = [
            ("split_edges", {"edge_indices": [True]}),
            ("split_edges", {"edge_indices": [100000]}),
            ("collapse_edges", {"edge_indices": [0, 1]}),
            ("bisect_plane", {"plane_co": [0, 0, 0], "plane_no": [0, 0, 0]}),
            (
                "bisect_plane",
                {
                    "plane_co": [0, 0, 0],
                    "plane_no": [1, 0, 0],
                    "clear_inner": True,
                    "clear_outer": True,
                },
            ),
            ("delete_faces", {"region": {"face_indices": [0]}, "arbitrary": 1}),
            ("fill_patch", {"loop": [0, 1, 2], "fair_iterations": 21}),
        ]
        for action, parameters in cases:
            with (
                self.subTest(action=action, parameters=parameters),
                self.assertRaises(ValueError),
            ):
                execute(mesh, action, parameters)
        self.assertEqual(mesh.fingerprint(), source)


if __name__ == "__main__":
    result = unittest.TextTestRunner(verbosity=2).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(SurgeryTests)
    )
    if not result.wasSuccessful():
        raise SystemExit(1)
