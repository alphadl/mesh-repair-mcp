"""Independent geometry verification regression cases, using real algorithms."""

from __future__ import annotations
import json
import unittest
import numpy as np
from mesh_repair_advanced.models import MeshData
from mesh_repair_advanced.verification import (
    triangle_intersections,
    verify_mesh,
    verification_schema,
)


def tetra():
    return MeshData(
        np.array([[0.0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]]),
        np.array([[0, 2, 1], [0, 1, 3], [0, 3, 2], [1, 2, 3]]),
    )


def triangles(vertices, faces):
    return MeshData(
        np.asarray(vertices, dtype=float), np.asarray(faces, dtype=np.int64)
    )


class VerificationTests(unittest.TestCase):
    def test_normal_shared_edges_and_vertices_do_not_false_positive(self):
        result = triangle_intersections(tetra())
        self.assertEqual(result["pairs"], [])
        self.assertEqual(result["coverage"], "complete_float")
        m = triangles(
            [[0, 0, 0], [1, 0, 0], [0, 1, 0], [-1, 0, 0], [0, -1, 0]],
            [[0, 1, 2], [0, 3, 4]],
        )
        self.assertEqual(triangle_intersections(m)["pairs"], [])
        edge = triangles(
            [[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, -1, 0]], [[0, 1, 2], [1, 0, 3]]
        )
        self.assertEqual(triangle_intersections(edge)["pairs"], [])

    def test_shared_vertex_crossing_is_not_skipped(self):
        m = triangles(
            [[0, 0, 0], [2, 0, 0], [0, 2, 0], [1, 1, 1], [1, 1, -1]],
            [[0, 1, 2], [0, 3, 4]],
        )
        result = triangle_intersections(m)
        self.assertEqual(result["violation_count"], 1)
        self.assertEqual(result["pairs"][0]["relation"], "shared_vertex_crossing")
        self.assertEqual(result["pairs"][0]["shared_vertex_indices"], [0])

    def test_shared_edge_coplanar_overlap_and_duplicate_faces_detected(self):
        m = triangles(
            [[0, 0, 0], [2, 0, 0], [0, 2, 0], [2, 2, 0]], [[0, 1, 2], [0, 1, 3]]
        )
        result = triangle_intersections(m)
        self.assertEqual(result["violation_count"], 1)
        self.assertEqual(result["pairs"][0]["relation"], "coplanar_overlap")
        duplicate = triangles([[0, 0, 0], [2, 0, 0], [0, 2, 0]], [[0, 1, 2], [2, 1, 0]])
        self.assertEqual(
            triangle_intersections(duplicate)["pairs"][0]["relation"],
            "duplicate_triangle",
        )

    def test_nonadjacent_coplanar_area_overlap_detected(self):
        m = triangles(
            [
                [0, 0, 0],
                [2, 0, 0],
                [0, 2, 0],
                [0.1, 0.1, 0],
                [0.7, 0.1, 0],
                [0.1, 0.7, 0],
            ],
            [[0, 1, 2], [3, 4, 5]],
        )
        self.assertEqual(triangle_intersections(m)["violation_count"], 1)
        translated = m.copy()
        translated.vertices += 1000000
        self.assertEqual(triangle_intersections(translated)["violation_count"], 1)

    def test_near_coplanar_gap_and_finite_budget_stay_unknown(self):
        m = triangles(
            [[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1e-9], [1, 0, 1e-9], [0, 1, 1e-9]],
            [[0, 1, 2], [3, 4, 5]],
        )
        result = triangle_intersections(m, tolerance=1e-8)
        self.assertEqual(result["coverage"], "limited")
        self.assertEqual(result["violation_count"], 0)
        limited = triangle_intersections(tetra(), max_tests=1)
        self.assertEqual(limited["tested_pairs"], 1)
        self.assertEqual(limited["coverage"], "limited")
        self.assertTrue(limited["truncated"])
        broad = triangle_intersections(tetra(), max_broadphase_tests=1)
        self.assertEqual(broad["broadphase_pairs_examined"], 1)
        self.assertEqual(broad["coverage"], "limited")

    def test_point_contact_is_uncertain_not_crossing(self):
        m = triangles(
            [[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 0], [-1, 0, 0], [0, -1, 0]],
            [[0, 1, 2], [3, 4, 5]],
        )
        result = triangle_intersections(m)
        self.assertEqual(result["violation_count"], 0)
        self.assertEqual(result["coverage"], "limited")
        self.assertEqual(result["pairs"][0]["relation"], "nonadjacent_contact")

    def test_near_gaps_never_become_false_crossings(self):
        gap = 1e-9
        coplanar = triangles(
            [
                [0, 0, 0],
                [1, 0, 0],
                [0, 1, 0],
                [1 + gap, 0, 0],
                [2 + gap, 0, 0],
                [1 + gap, 1, 0],
            ],
            [[0, 1, 2], [3, 4, 5]],
        )
        result = triangle_intersections(coplanar, tolerance=1e-8)
        self.assertEqual(result["violation_count"], 0)
        self.assertEqual(result["coverage"], "limited")
        almost = triangles(
            [[0, 0, gap], [1, 0, gap], [0, 1, 0.2], [0, 0, 0], [1, 0, 0], [0, -1, 1]],
            [[0, 1, 2], [3, 4, 5]],
        )
        self.assertEqual(
            triangle_intersections(almost, tolerance=1e-8)["violation_count"], 0
        )

    def test_topology_bounds_closed_and_components_are_actually_checked(self):
        report = verify_mesh(
            tetra(),
            options={
                "require_closed": True,
                "expected_components": 1,
                "bounds": {"min": [0, 0, 0], "max": [1, 1, 1]},
            },
        )
        self.assertEqual(report["status"], "pass")
        report = verify_mesh(
            tetra(),
            options={
                "expected_components": 2,
                "bounds": {"min": [0, 0, 0], "max": [0.5, 1, 1]},
            },
        )
        self.assertEqual(report["checks"]["components"]["status"], "fail")
        self.assertEqual(report["checks"]["bounds"]["status"], "fail")
        opened = tetra()
        opened.faces = opened.faces[:-1]
        self.assertEqual(
            verify_mesh(opened, options={"require_closed": True})["checks"]["closed"][
                "status"
            ],
            "fail",
        )

    def test_surface_distance_measures_triangles_not_vertex_nn(self):
        base = triangles([[0, 0, 0], [2, 0, 0], [0, 2, 0]], [[0, 1, 2]])
        subdivided = triangles(
            [[0, 0, 0], [2, 0, 0], [0, 2, 0], [2 / 3, 2 / 3, 0]],
            [[0, 1, 3], [1, 2, 3], [2, 0, 3]],
        )
        report = verify_mesh(
            subdivided,
            reference=base,
            options={"surface_samples": 32, "max_surface_distance": 1e-6},
        )
        distance = report["metrics"]["surface_distance"]
        self.assertLess(distance["max_distance"], 1e-12)
        self.assertIn("full_target_triangles", distance["method"])
        self.assertEqual(report["checks"]["surface_distance"]["status"], "unknown")
        self.assertTrue(report["checks"]["surface_distance"]["sampled_pass"])

    def test_surface_offset_and_normal_change_fail_requested_constraints(self):
        reference = triangles([[0, 0, 0], [2, 0, 0], [0, 2, 0]], [[0, 1, 2]])
        moved = reference.copy()
        moved.vertices[:, 2] += 0.2
        report = verify_mesh(
            moved,
            reference=reference,
            options={"max_surface_distance": 0.1, "surface_samples": 16},
        )
        self.assertAlmostEqual(
            report["metrics"]["surface_distance"]["max_distance"], 0.2
        )
        self.assertEqual(report["checks"]["surface_distance"]["status"], "fail")
        flipped = reference.copy()
        flipped.faces = flipped.faces[:, [0, 2, 1]]
        report = verify_mesh(
            flipped, reference=reference, options={"max_normal_angle_degrees": 30}
        )
        self.assertAlmostEqual(
            report["metrics"]["surface_distance"]["normal_max_angle_degrees"], 180
        )
        self.assertEqual(report["checks"]["normal_deviation"]["status"], "fail")

    def test_missing_reference_and_distance_budget_never_fake_pass(self):
        report = verify_mesh(tetra(), options={"max_surface_distance": 1})
        self.assertEqual(report["checks"]["reference_constraints"]["status"], "unknown")
        moved = tetra()
        moved.vertices[:, 0] += 0.01
        report = verify_mesh(
            moved,
            reference=tetra(),
            options={"max_surface_distance": 1, "max_distance_tests": 1},
        )
        self.assertIsNone(report["metrics"]["surface_distance"]["max_distance"])
        self.assertEqual(report["checks"]["surface_distance"]["status"], "unknown")

    def test_unsupported_or_invalid_options_rejected_and_json_finite(self):
        for options in (
            {"unsupported": True},
            {"max_tests": True},
            {"tolerance": float("nan")},
            {"min_thickness": 0},
            {"max_normal_angle_degrees": 181},
        ):
            with self.subTest(options=options), self.assertRaises(ValueError):
                verify_mesh(tetra(), options=options)
        self.assertFalse(verification_schema()["additionalProperties"])
        json.dumps(verify_mesh(tetra(), reference=tetra()), allow_nan=False)

    def test_degenerate_faces_not_certified(self):
        m = triangles([[0, 0, 0], [1, 0, 0], [2, 0, 0]], [[0, 1, 2]])
        report = verify_mesh(m)
        self.assertEqual(report["status"], "fail")
        self.assertEqual(report["metrics"]["intersections"]["coverage"], "limited")

    def test_signed_volume_stable_across_distant_closed_shells_and_unused_vertices(self):
        from mesh_repair_advanced.backends.numpy_backend import NumpyBackend

        backend = NumpyBackend()
        base = tetra()
        v, f = base.vertices, base.faces

        pair = MeshData(np.vstack([v, v + 1e8]), np.vstack([f, f + 4]))
        pair_stats = backend.inspect_topology(pair)
        self.assertAlmostEqual(pair_stats["signed_volume"], 1 / 3, places=12)
        self.assertEqual(pair_stats["inward_components"], 0)

        cancelled = MeshData(
            np.vstack([v, v + 1e8]), np.vstack([f, f[:, [0, 2, 1]] + 4])
        )
        cancelled_stats = backend.inspect_topology(cancelled)
        self.assertAlmostEqual(cancelled_stats["signed_volume"], 0.0, places=12)
        self.assertEqual(cancelled_stats["inward_components"], 1)

        with_unused = MeshData(
            np.vstack([v, [[1e8, 1e8, 1e8]]]), f.copy()
        )
        unused_stats = backend.inspect_topology(with_unused)
        self.assertAlmostEqual(unused_stats["signed_volume"], 1 / 6, places=12)
        self.assertEqual(unused_stats["unused_vertices"], 1)

        opened = tetra()
        opened.faces = opened.faces[:-1]
        self.assertIsNone(backend.inspect_topology(opened)["signed_volume"])


if __name__ == "__main__":
    unittest.main()
