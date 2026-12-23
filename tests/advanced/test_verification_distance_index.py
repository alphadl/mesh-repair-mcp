"""Compare the indexed float64 queries to exhaustive surface distances."""

import unittest

import numpy as np

from mesh_repair_advanced.models import MeshData
from mesh_repair_advanced.verification import _surface_deviation, _TriangleDistanceIndex


def independent_closest(point, triangle):
    """Scalar projection and segment minimization, independent of the index kernel."""
    a, b, c = triangle
    normal = np.cross(b - a, c - a)
    candidates = []
    if np.linalg.norm(normal) == 0:
        return None
    unit = normal / np.linalg.norm(normal)
    projection = point - unit * ((point - a) @ unit)
    uv = np.linalg.lstsq(np.column_stack((b - a, c - a)), projection - a, rcond=None)[0]
    if min(uv) >= 0 and sum(uv) <= 1:
        candidates.append(projection)
    for first, second in ((a, b), (b, c), (c, a)):
        edge = second - first
        position = np.clip(float((point - first) @ edge / (edge @ edge)), 0, 1)
        candidates.append(first + position * edge)
    closest = min(candidates, key=lambda p: np.linalg.norm(p - point))
    return np.linalg.norm(closest - point), closest, unit


def triangle_soup(faces):
    xyz = np.asarray(faces, dtype=float).reshape(-1, 3)
    return MeshData(xyz, np.arange(len(xyz)).reshape(-1, 3))


def sparse_mesh(count):
    triangles = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0]], dtype=float)
    offsets = np.arange(count)[:, None, None] * np.array([10, 0, 0])
    return triangle_soup(triangles + offsets)


class SurfaceDistanceIndexTests(unittest.TestCase):
    def test_index_matches_independent_exhaustive_distances_and_normals(self):
        rng = np.random.default_rng(9102)
        faces = rng.normal(size=(49, 3, 3))
        faces[-1] = 0  # A degenerate triangle cannot become the nearest surface.
        for scale, offset in ((1, 0), (0.002, 1e6)):
            mesh = triangle_soup(faces * scale + offset)
            tree = _TriangleDistanceIndex(mesh)
            triangles = mesh.vertices[mesh.faces]
            for query in rng.normal(size=(12, 3)) * scale + offset:
                brute = [
                    (i, independent_closest(query, t)) for i, t in enumerate(triangles)
                ]
                expected_face, (distance, point, normal) = min(
                    ((i, r) for i, r in brute if r is not None),
                    key=lambda pair: pair[1][0],
                )
                hit, tested, complete = tree.nearest(query, len(triangles))
                self.assertTrue(complete)
                self.assertLessEqual(tested, len(triangles))
                self.assertEqual(hit.face, expected_face)
                self.assertAlmostEqual(
                    np.sqrt(hit.squared_distance), distance, delta=1e-9
                )
                np.testing.assert_allclose(hit.point, point, atol=1e-9, rtol=0)
                np.testing.assert_allclose(hit.normal, normal, atol=1e-12)

    def test_ties_between_leaves_choose_lowest_original_face(self):
        xs = [1, -1] + [i for i in range(-10, 11) if abs(i) > 1]
        faces = np.array([[[x, -1, -1], [x, 1, -1], [x, 0, 1]] for x in xs])
        faces[1] = faces[1, ::-1]  # Equal distance, opposite normal.
        tree = _TriangleDistanceIndex(triangle_soup(faces))
        hit, _, complete = tree.nearest(np.zeros(3), len(xs))
        self.assertTrue(complete)
        self.assertEqual(hit.squared_distance, 1)
        self.assertEqual(hit.face, 0)
        np.testing.assert_array_equal(hit.normal, [1, 0, 0])
        np.testing.assert_array_equal(hit.point, [1, 0, 0])

    def test_exhausting_budget_discards_an_unproven_hit(self):
        mesh = sparse_mesh(2)
        query = np.array([10.1, 0.1, 0.0])  # The untested second triangle contains it.
        tree = _TriangleDistanceIndex(mesh)
        hit, tested, complete = tree.nearest(query, 1)
        self.assertEqual(tested, 1)
        self.assertFalse(complete)
        self.assertIsNone(hit)
        hit, _, complete = tree.nearest(query, 2)
        self.assertTrue(complete)
        self.assertEqual(hit.face, 1)
        self.assertEqual(hit.squared_distance, 0)

    def test_sparse_mesh_finishes_bidirectional_queries_under_small_budget(self):
        mesh = sparse_mesh(2048)
        reference = MeshData(mesh.vertices + [0, 0, 0.25], mesh.faces)
        samples, budget = 24, 512
        metrics = _surface_deviation(mesh, reference, samples, budget)
        self.assertEqual(metrics["spatial_index"], "float64_triangle_aabb")
        self.assertEqual(metrics["coverage"], "sampled")
        self.assertAlmostEqual(metrics["max_distance"], 0.25)
        for row in metrics["directions"]:
            self.assertEqual(row["samples_tested"], samples)
            self.assertFalse(row["budget_exhausted"])
        self.assertLessEqual(
            sum(row["triangle_distance_tests"] for row in metrics["directions"]), budget
        )

    def test_partial_bidirectional_search_accounts_for_unfinished_samples(self):
        mesh = sparse_mesh(32)
        reference = MeshData(mesh.vertices + [0, 0, 0.25], mesh.faces)
        metrics = _surface_deviation(mesh, reference, 16, 38)
        self.assertEqual(metrics["coverage"], "limited")
        self.assertGreater(metrics["normal_samples_tested"], 0)
        for row in metrics["directions"]:
            self.assertGreater(row["samples_tested"], 0)
            self.assertLess(row["samples_tested"], 16)
            self.assertTrue(row["budget_exhausted"])
            self.assertEqual(row["coverage"], "limited")
        self.assertEqual(
            sum(row["triangle_distance_tests"] for row in metrics["directions"]), 38
        )
        self.assertAlmostEqual(metrics["max_distance"], 0.25)
