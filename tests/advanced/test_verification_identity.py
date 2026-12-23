"""Zero deviation needs complete equality evidence, never a lucky sample."""

import unittest

import numpy as np

from mesh_repair_advanced.models import MeshData
from mesh_repair_advanced.verification import verify_mesh


def tetra():
    return MeshData(
        [[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]],
        [[0, 2, 1], [0, 1, 3], [0, 3, 2], [1, 2, 3]],
    )


ZERO = {"max_surface_distance": 0, "max_normal_angle_degrees": 0}


class ExactReferenceTests(unittest.TestCase):
    def assert_exact(self, candidate, reference):
        report = verify_mesh(candidate, reference, ZERO)
        self.assertEqual(report["status"], "pass")
        for name in ("surface_distance", "normal_deviation"):
            check = report["checks"][name]
            self.assertEqual(check["status"], "pass")
            self.assertEqual(check["coverage"], "exact_oriented_triangles")
            self.assertTrue(check["exact_pass"])
            self.assertFalse(check["sampled_pass"])
        self.assertEqual(report["metrics"]["surface_distance"]["max_distance"], 0)
        return report

    def test_equal_closed_geometry_proves_zero_without_distance_samples(self):
        base = tetra()
        report = self.assert_exact(base.copy(), base)
        self.assertEqual(report["metrics"]["surface_distance"]["normal_samples_tested"], 0)
        tiny = verify_mesh(base, base.copy(), ZERO | {"max_distance_tests": 1})
        self.assertEqual(tiny["status"], "pass")
        self.assertEqual(sum(row["triangle_distance_tests"] for row in
                             tiny["metrics"]["surface_distance"]["directions"]), 0)

    def test_reindex_reorder_and_cyclic_rotation_preserve_oriented_surface(self):
        base = tetra()
        permutation = np.array([2, 0, 3, 1])
        inverse = np.argsort(permutation)
        candidate = MeshData(
            base.vertices[permutation], inverse[base.faces[::-1]][:, [1, 2, 0]]
        )
        self.assertNotEqual(candidate.fingerprint(), base.fingerprint())
        self.assert_exact(candidate, base)

    def test_session_shape_guard_accepts_complete_identity_evidence(self):
        from mesh_repair_advanced.core import _shape_change

        base = tetra()
        candidate = MeshData(base.vertices[::-1], 3 - base.faces[::-1])
        measured = _shape_change(base, candidate)
        self.assertTrue(measured["measurement_valid"])
        self.assertFalse(measured["sampled"])
        self.assertEqual(measured["method"], "exact_oriented_triangle_equivalence")
        self.assertEqual(measured["max_distance_ratio"], 0)
        moved = candidate.copy()
        moved.vertices[:, 0] += 0.01
        sampled = _shape_change(base, moved)
        self.assertTrue(sampled["measurement_valid"])
        self.assertTrue(sampled["sampled"])
        self.assertGreater(sampled["max_distance_ratio"], 0)

    def test_unused_points_and_signed_zero_do_not_change_triangle_surface(self):
        base = tetra()
        candidate = MeshData(np.vstack((base.vertices, [42, 9, 8])), base.faces)
        candidate.vertices[0] = -0.0
        self.assert_exact(candidate, base)

    def test_reversed_triangle_is_not_an_equality_proof(self):
        base = MeshData([[0, 0, 0], [1, 0, 0], [0, 1, 0]], [[0, 1, 2]])
        flipped = MeshData(base.vertices, [[0, 2, 1]])
        report = verify_mesh(flipped, base, ZERO)
        self.assertEqual(report["checks"]["normal_deviation"]["status"], "fail")
        self.assertFalse(report["checks"]["normal_deviation"]["exact_pass"])

    def test_duplicate_multiplicity_and_missing_triangle_are_not_equal(self):
        base = tetra()
        for faces in (base.faces[:-1], np.vstack((base.faces, base.faces[0])),
                      base.faces[[0, 0, 2, 3]]):
            with self.subTest(faces=faces.tolist()):
                report = verify_mesh(MeshData(base.vertices, faces), base, ZERO)
                self.assertNotEqual(report["metrics"]["surface_distance"]["coverage"],
                                    "exact_oriented_triangles")

    def test_small_deformation_and_retriangulation_remain_sampled(self):
        base = tetra()
        moved = base.copy()
        moved.vertices[1, 0] = np.nextafter(1.0, 2.0)
        report = verify_mesh(moved, base, ZERO)
        self.assertEqual(report["checks"]["surface_distance"]["status"], "unknown")
        self.assertFalse(report["checks"]["surface_distance"]["exact_pass"])
        square = MeshData([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]],
                          [[0, 1, 2], [0, 2, 3]])
        split = MeshData(square.vertices, [[0, 1, 3], [1, 2, 3]])
        result = verify_mesh(split, square, ZERO)
        self.assertEqual(result["checks"]["surface_distance"]["status"], "unknown")

    def test_exact_surface_does_not_skip_topology_or_intersection_budget(self):
        base = tetra()
        limited = verify_mesh(base, base.copy(), ZERO | {"max_tests": 1})
        self.assertTrue(limited["checks"]["surface_distance"]["exact_pass"])
        self.assertEqual(limited["checks"]["self_intersections"]["status"], "unknown")
        self.assertEqual(limited["status"], "unknown")
        split_indices = MeshData(base.vertices[base.faces].reshape(-1, 3),
                                 np.arange(12).reshape(-1, 3))
        result = verify_mesh(split_indices, base, ZERO | {"require_closed": True})
        self.assertTrue(result["checks"]["surface_distance"]["exact_pass"])
        self.assertEqual(result["checks"]["closed"]["status"], "fail")

    def test_invalid_geometry_and_invalid_options_never_use_the_fast_path(self):
        invalid = tetra()
        invalid.vertices[0, 0] = np.nan
        with self.assertRaises(ValueError):
            verify_mesh(invalid, invalid, ZERO)
        base = tetra()
        with self.assertRaises(ValueError):
            verify_mesh(base, base.copy(), ZERO | {"max_distance_tests": 0})
        degenerate = MeshData([[0, 0, 0], [1, 0, 0], [2, 0, 0]], [[0, 1, 2]])
        report = verify_mesh(degenerate, degenerate.copy(), ZERO)
        self.assertEqual(report["status"], "fail")
        self.assertFalse(report["checks"]["normal_deviation"]["exact_pass"])


if __name__ == "__main__":
    unittest.main()
