"""Bounded triangles can be far apart even when their planes nearly touch."""

import unittest

import numpy as np

from mesh_repair_advanced.models import MeshData
from mesh_repair_advanced.verification import triangle_intersections


class NearContactTests(unittest.TestCase):
    def inspect(self, other, scale=1.0, offset=0.0, reverse=False):
        base = [[0, 0, 0], [2, 0, 0], [0, 2, 0]]
        vertices = np.array(base + other) * scale + offset
        faces = np.arange(6).reshape(2, 3)
        mesh = MeshData(vertices, faces[::-1, ::-1] if reverse else faces)
        result = triangle_intersections(mesh, tolerance=1e-8 * scale)
        self.assertEqual(result["tested_pairs"], 1)
        return result

    def test_separated_rim_and_wall_despite_overlapping_boxes(self):
        # Every point of the base has x+y+z <= 2. The wall has x+y+z >= 2.4,
        # yet its bottom corner is within the plane tolerance of the base.
        wall = [[1.2, 1.2, 1e-9], [1.2, 1.2, 1], [1.2, 0.2, 1]]
        for scale, offset in [(1, 0), (1e-3, 0), (1e6, 1e10)]:
            for reverse in (False, True):
                with self.subTest(scale=scale, offset=offset, reverse=reverse):
                    result = self.inspect(wall, scale, offset, reverse)
                    self.assertEqual(result["pairs"], [])
                    self.assertEqual(result["coverage"], "complete_float")

    def test_parallel_triangles_separated_in_their_plane(self):
        other = [[1.2, 1.2, 1e-9], [2, 1.2, 1e-9], [1.2, 2, 1e-9]]
        self.assertEqual(self.inspect(other)["coverage"], "complete_float")

    def test_close_corner_at_or_inside_tolerance_remains_uncertain(self):
        for gap in (1e-10, 1e-8):
            wall = [[1, 1, gap], [1, 1, 1], [1, 0, 1]]
            result = self.inspect(wall)
            self.assertEqual(result["coverage"], "limited")
            self.assertEqual(result["uncertain_pairs"], 1)
            self.assertEqual(result["violation_count"], 0)

    def test_unresolved_world_coordinates_still_limit_coverage(self):
        wall = [[1.2, 1.2, 1e-9], [1.2, 1.2, 1], [1.2, 0.2, 1]]
        result = self.inspect(wall, offset=1e12)
        self.assertTrue(result["numerical_resolution_limited"])
        self.assertEqual(result["coverage"], "limited")

    def test_shallow_crossing_is_retained(self):
        wall = [[0.4, 0.4, -1e-9], [0.4, 0.4, 1], [0.4, 1.4, -1e-9]]
        result = self.inspect(wall)
        self.assertEqual(result["violation_count"], 1)
        self.assertEqual(result["pairs"][0]["relation"], "triangle_crossing")
