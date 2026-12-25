"""The fast path must handle contacts, not just disconnected triangle soups."""

import json
import unittest

import numpy as np

from mesh_repair_advanced.intersection_index import box_pairs, unresolved
from mesh_repair_advanced.models import MeshData
from mesh_repair_advanced.verification import (
    _intersection_search,
    triangle_intersections,
    verification_schema,
)


def grid(n):
    x, y = np.meshgrid(np.arange(n + 1), np.arange(n + 1))
    vertices = np.column_stack((x.ravel(), y.ravel(), np.zeros(x.size)))
    corner = (x + (n + 1) * y)[:-1, :-1].reshape(-1, 1)
    faces = np.vstack((corner + [0, 1, n + 1], corner + [1, n + 2, n + 1]))
    return MeshData(vertices, faces)


def repeated(vertices, faces, n=129):
    """Add distant translated copies to exercise the production path."""
    shift = np.arange(n)[:, None, None] * [8, 0, 0]
    points = np.asarray(vertices, dtype=float) + shift
    indices = np.asarray(faces) + np.arange(n)[:, None, None] * len(vertices)
    return MeshData(points.reshape(-1, 3), indices.reshape(-1, 3))


class IntersectionIndexTests(unittest.TestCase):
    def test_box_pairs_match_all_pairs_including_flat_axes_and_morton_ties(self):
        rng = np.random.default_rng(914)
        for count in (1, 2, 3, 255, 256, 257, 311):
            low = rng.integers(-2, 3, (count, 3)).astype(float)
            high = low + rng.uniform(0, 1, size=low.shape)
            low[:, 1] = high[:, 1] = 9
            low[:count // 2] = high[:count // 2] = [0, 9, 0]
            tol = 0.02
            a, b = np.triu_indices(count, k=1)
            hits = (high[a] >= low[b] - tol).all(axis=1)
            hits &= (high[b] >= low[a] - tol).all(axis=1)
            expected = set(zip(a[hits], b[hits]))
            state = {"examined": 0, "stopped": False}
            actual = []
            for p, q in box_pairs(low, high, tol, 1_000_000, state):
                actual.extend(zip(p, q))
            self.assertEqual(len(actual), len(expected))
            self.assertEqual(set(actual), expected)
            self.assertFalse(state["stopped"])

    def test_known_crossings_contacts_and_degeneracies_match_scalar(self):
        base = [[0, 0, 0], [2, 0, 0], [0, 2, 0]]
        cases = (
            ([[1, 1, 1], [1, 1, -1]], [0, 3, 4], "shared_vertex_crossing"),
            ([[2, 2, 0]], [0, 1, 3], "coplanar_overlap"),
            ([], [1, 0, 2], "duplicate_triangle"),
            ([], [0, 0, 1], "degenerate_pair"),
            ([[0, 0, 0], [-1, 0, 0], [0, -1, 0]], [3, 4, 5], "nonadjacent_contact"),
            ([[1, 1, 1e-9], [1, 1, 1], [1, 0, 1]], [3, 4, 5], "near_plane_contact"),
            ([[0.4, 0.4, -1e-9], [0.4, 0.4, 1], [0.4, 1.4, -1e-9]], [3, 4, 5],
             "triangle_crossing"),
        )
        for extra, other, relation in cases:
            with self.subTest(relation=relation):
                mesh = repeated(base + extra, [[0, 1, 2], other])
                result = triangle_intersections(mesh)
                scalar = _intersection_search(
                    mesh, 200, 200000, 1e-8, 2000000, accelerated=False
                )
                json.dumps(result, allow_nan=False)
                self.assertEqual(result["broadphase"], "numpy_morton_aabb_float64")
                self.assertEqual(result["pairs"][0]["relation"], relation)
                self.assertCountEqual(result["pairs"], scalar["pairs"])
                self.assertTrue(result["search_complete"])
                for key in ("coverage", "violation_count", "uncertain_pairs"):
                    self.assertEqual(result[key], scalar[key])

    def test_constructed_intersections_are_never_fast_rejected(self):
        # Pairs contain a common segment through the midpoint of both
        # opposite edges. Apply the same random affine maps to both faces.
        rng = np.random.default_rng(73)
        n = 512
        maps = rng.normal(size=(n, 3, 3))
        shifts = rng.normal(size=(n, 1, 3))
        for common in (0, 1, 2):
            a = np.array([[0, 0, 0], [1, 1, 0], [1, -1, 0]], dtype=float)
            b = np.array([[0, 0, 0], [1, 0, -1], [1, 0, 1]], dtype=float)
            if common == 0:
                b[0, 0] = -1.0
            if common == 2:
                b[1], b[2] = a[1], [1, 0, 0]
            triangles = np.concatenate((a @ maps + shifts, b @ maps + shifts))
            indices = np.arange(6 * n).reshape(-1, 3)
            indices[n:, :common] = indices[:n, :common]
            i = np.arange(n)
            for scale in (0.001, 1.0, 1e6):
                keep = unresolved(indices, triangles * scale, i, i + n, 1e-8 * scale)
                self.assertTrue(keep.all())

    def test_shallow_crossing_is_not_mistaken_for_separation(self):
        # The two plane distances change sign. The angle is below the
        # angular tolerance even though one corner exceeds the linear one.
        vertices = [[0, 0, 0], [1, 1, 0], [0, 1, 0],
                    [0, 0, -1.5e-9], [1, 1, 1.13e-8], [0, 1, 4.9e-9]]
        for count in (1, 129):
            with self.subTest(repeats=count):
                mesh = repeated(vertices, [[0, 1, 2], [3, 4, 5]], count)
                result = triangle_intersections(mesh)
                self.assertEqual("limited", result["coverage"])
                self.assertEqual(count, result["uncertain_pairs"])
                resolved = triangle_intersections(mesh, tolerance=1e-10)
                self.assertEqual(count, resolved["violation_count"])

    def test_skinny_shared_edge_is_deferred_when_plane_distance_is_unreliable(self):
        # Long, nearly aligned rays. Their projected lengths alone give a
        # misleadingly small roundoff bound on the scalar triple product.
        vertices = np.array(
            [[0, 0, 0], [1, 0, 0], [0.8, 1e-6, 0], [0.9, 1e-6, 2e-7]]
        )
        faces = np.array([[0, 1, 2], [0, 1, 3]])
        keep = unresolved(faces, vertices[faces], np.array([0]), np.array([1]), 1e-8)
        self.assertTrue(keep[0])

    def test_regular_grid_clips_only_unresolved_pairs(self):
        result = triangle_intersections(grid(128), max_tests=5)
        self.assertEqual(result["coverage"], "complete_float")
        self.assertTrue(result["search_complete"])
        self.assertFalse(result["budget_exhausted"])
        self.assertGreater(result["fast_rejections"], 200000)
        self.assertLessEqual(result["tested_pairs"], 5)
        self.assertEqual(result["candidate_count"], 0)

    def test_budget_stops_and_report_truncation_are_distinct(self):
        broad = triangle_intersections(grid(16), max_broadphase_tests=73)
        self.assertEqual(broad["broadphase_pairs_examined"], 73)
        self.assertTrue(broad["budget_exhausted"])
        self.assertFalse(broad["search_complete"])
        self.assertEqual(broad["coverage"], "limited")
        duplicate = repeated([[0, 0, 0], [1, 0, 0], [0, 1, 0]], [[0, 1, 2], [1, 2, 0]])
        narrow = triangle_intersections(duplicate, max_tests=3)
        self.assertEqual(narrow["violation_count"], 3)
        self.assertTrue(narrow["budget_exhausted"])
        self.assertEqual(narrow["coverage"], "limited")
        reports = triangle_intersections(duplicate, max_pairs=1)
        self.assertEqual(reports["violation_count"], 129)
        self.assertEqual(len(reports["pairs"]), 1)
        self.assertTrue(reports["search_complete"])
        self.assertTrue(reports["truncated"])
        self.assertFalse(reports["budget_exhausted"])
        limit = verification_schema()["properties"]["max_broadphase_tests"]
        self.assertEqual(limit["default"], 2_000_000)
        with self.assertRaises(ValueError):
            triangle_intersections(duplicate, max_broadphase_tests=limit["maximum"] + 1)


if __name__ == "__main__":
    unittest.main()
