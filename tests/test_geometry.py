import hashlib
import json
import unittest
from dataclasses import FrozenInstanceError

from agentic_mesh.geometry import Surface, apply, inspect


def tetra(scale=1.0, origin=(0.0, 0.0, 0.0)):
    unit = [(0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1)]
    points = [tuple(a + scale * b for a, b in zip(origin, p)) for p in unit]
    return Surface(points, [(0, 2, 1), (0, 1, 3), (2, 3, 1), (3, 2, 0)])


def combined(a, b):
    offset = len(a.points)
    return Surface(
        a.points + b.points,
        a.triangles + tuple(tuple(i + offset for i in f) for f in b.triangles),
    )


class GeometryTests(unittest.TestCase):
    def test_surface_freezes_inputs_and_canonicalizes_zero(self):
        points = [[-0.0, 0, 0], [0, 1, 0], [1, 0, 0]]
        triangles = [[0, 1, 2]]
        surface = Surface(points, triangles)
        digest = surface.digest
        points[0][0] = 7.0
        triangles[0].reverse()
        self.assertEqual(surface.points[0], (0.0, 0.0, 0.0))
        self.assertEqual(surface.triangles[0], (0, 1, 2))
        self.assertEqual(len(bytes.fromhex(digest)), hashlib.sha256().digest_size)
        self.assertEqual(Surface(surface.points, surface.triangles).digest, digest)
        self.assertNotEqual(Surface(surface.points, triangles).digest, digest)
        with self.assertRaises(FrozenInstanceError):
            surface.digest = "tampered"

    def test_surface_validation(self):
        for update in [
            ([], []),
            ([(0, 1)], [(0, 0, 0)]),
            ([(float("nan"), 0, 1)], [(0, 0, 0)]),
            ([(True, 0, 1)], [(0, 0, 0)]),
            ([(0, 0, 0)], [[0.5, 0, 0]]),
            ([(0, 0, 0)], [[0, -1, 0]]),
            ([(0, 0, 0)], [[0, 1, 0]]),
            ([(0, 0, 0)], [[True, 0, 0]]),
            (None, []),
        ]:
            with self.subTest(inputs=update), self.assertRaises(ValueError):
                Surface(*update)

    def test_compact_remaps_only_unused_slots(self):
        mesh = Surface(
            [(0, 1, 0), (6, 7, 8), (1, 0, 0), (0, 0, 0), (0, 0, 0)],
            [(3, 0, 2), (4, 2, 0)],
        )
        candidate = apply(mesh, "compact")
        self.assertEqual(candidate.points, (mesh.points[0], *mesh.points[2:]))
        self.assertEqual(candidate.triangles, ((2, 0, 1), (3, 1, 0)))
        self.assertEqual(apply(candidate, "compact").digest, candidate.digest)
        self.assertEqual(inspect(mesh)["unused_vertices"], 1)

    def test_clean_keeps_first_face_orientation_and_distinct_indices(self):
        mesh = Surface(
            [(0, 0, 0), (1, 0, 0), (0, 1, 0), (2, 0, 0), (0, 0, 0)],
            [(0, 2, 1), (1, 2, 0), (0, 1, 3), (4, 1, 2), (4, 4, 1)],
        )
        before = inspect(mesh)
        self.assertEqual(before["duplicate_faces"], 1)
        self.assertEqual(before["degenerate_faces"], 2)
        candidate = apply(mesh, "clean")
        self.assertEqual(candidate.triangles, ((0, 2, 1), (3, 1, 2)))
        self.assertEqual(candidate.points[-1], candidate.points[0])
        self.assertEqual(apply(candidate, "clean").digest, candidate.digest)

    def test_empty_cleanup_refusal(self):
        mesh = Surface([(0, 0, 0), (1, 1, 1), (3, 3, 3)], [(0, 1, 2)])
        with self.assertRaisesRegex(ValueError, "no triangles"):
            apply(mesh, "clean")
        self.assertEqual(len(mesh.triangles), 1)

    def test_open_patch_keeps_root_winding_and_flips_only_the_other_face(self):
        mesh = Surface(
            [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)], [(0, 1, 2), (0, 3, 2)]
        )
        self.assertEqual(inspect(mesh)["winding_conflicts"], 1)
        result = apply(mesh, "orient")
        self.assertEqual(result.triangles, ((0, 1, 2), (0, 2, 3)))
        report = inspect(result)
        self.assertEqual(report["winding_conflicts"], 0)
        self.assertEqual(report["boundary_edges"], 4)
        self.assertIsNone(report["self_intersection"])

    def test_disjoint_shells_can_be_oriented_independently(self):
        a, b = tetra(), tetra(origin=(3, 0, 0))
        inward = Surface(a.points, [(a, c, b) for a, b, c in a.triangles])
        mesh = combined(inward, b)
        self.assertEqual(inspect(mesh)["inward_shells"], 1)
        self.assertEqual(apply(mesh, "orient"), combined(a, b))

    def test_nested_shells_refuse_orientation(self):
        mesh = combined(tetra(10), tetra(0.5, (1, 1, 1)))
        self.assertTrue(inspect(mesh)["orientation_ambiguous"])
        with self.assertRaisesRegex(ValueError, "shell orientation ambiguous"):
            apply(mesh, "orient")

    def test_pinched_vertex_and_nonmanifold_edge_are_distinct(self):
        mesh = Surface(
            [(0, 0, 0), (1, 0, 0), (0, 1, 0), (-1, 0, 0), (0, -1, 0)],
            [(0, 1, 2), (0, 3, 4)],
        )
        self.assertEqual(inspect(mesh)["nonmanifold_vertices"], 1)
        self.assertEqual(inspect(mesh)["nonmanifold_edges"], 0)
        with self.assertRaisesRegex(ValueError, "manifold orientation"):
            apply(mesh, "orient")
        crowded = Surface(mesh.points, [(0, 1, 2), (0, 1, 4), (0, 1, 3)])
        # Face (0,1,3) is collinear and does not contribute incidence.
        self.assertEqual(inspect(crowded)["nonmanifold_edges"], 0)
        crowded = Surface(mesh.points + ((0, 0, 1),), [(0, 1, 2), (0, 1, 4), (0, 1, 5)])
        self.assertEqual(inspect(crowded)["nonmanifold_edges"], 1)

    def test_exact_predicates_on_extreme_binary64_scales(self):
        for scale in [5e-324, 1e-300, 1e300]:
            mesh = tetra(scale)
            with self.subTest(scale=scale):
                report = inspect(mesh)
                self.assertEqual(report["degenerate_faces"], 0)
                self.assertEqual(report["closed_shells"], 1)
                self.assertFalse(report["orientation_ambiguous"])
                self.assertEqual(apply(mesh, "orient").digest, mesh.digest)
                json.dumps(report, allow_nan=False)


if __name__ == "__main__":
    unittest.main()
