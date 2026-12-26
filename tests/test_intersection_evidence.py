"""Positive evidence must survive a bounded report without turning ambiguity into failure."""

import unittest

import numpy as np

from mesh_repair_advanced.intersection_index import unresolved
from mesh_repair_advanced.models import MeshData
from mesh_repair_advanced.verification import triangle_intersections, verify_mesh


class IntersectionEvidenceTests(unittest.TestCase):
    def test_skew_fan_separates_only_at_common_vertex(self):
        # Signed rays have a misleading mean direction, but the x=0
        # plane strictly separates both triangles everywhere except ID 0.
        mesh = MeshData(
            [[0, 0, 0], [1, 1, -1e-8], [1, 2, 1.5e-8],
             [-1, 4, 1e-8], [-1, -2, 5e-9]],
            [[1, 2, 0], [3, 4, 0]],
        )
        for faces in (mesh.faces, mesh.faces[:, ::-1], mesh.faces[::-1]):
            keep = unresolved(faces, mesh.vertices[faces], np.array([0]), np.array([1]), 1e-8)
            self.assertFalse(keep[0])
            result = triangle_intersections(MeshData(mesh.vertices, faces))
            self.assertEqual(result["coverage_reasons"], [])
            self.assertEqual(result["pairs"], [])

    def test_near_corner_cannot_inflate_single_point_into_crossing(self):
        # The vertical triangle touches at x=1.2 only. Expanding the cut
        # by 1e-8 would include x=0.2 and create a spurious unit segment.
        vertices = [[0, 0, 0], [2, 0, 0], [0, 2, 0],
                    [0.2, 0.2, 1e-9], [1.2, 0.2, 0], [0.5, 0.2, 1]]
        for faces in ([[0, 1, 2], [3, 4, 5]], [[5, 4, 3], [2, 1, 0]]):
            result = triangle_intersections(MeshData(vertices, faces))
            self.assertEqual(result["coverage_reasons"], ["ambiguous_contacts"])
            self.assertEqual(result["uncertain_pairs"], 1)
            self.assertEqual(result["violation_count"], 0)
            self.assertIsNone(result["pairs"][0]["segment_points"])

    def test_confirmed_segment_uses_the_unexpanded_cut(self):
        # A sloped edge crosses z=0 at x=0.7, well short of the near
        # endpoint at x=1.2. The other crossing is near x=0.2.
        mesh = MeshData(
            [[0, 0, 0], [2, 0, 0], [0, 2, 0],
             [0.2, 0.2, -1e-9], [1.2, 0.2, 1e-9], [0.1, 0.2, 1]],
            [[0, 1, 2], [3, 4, 5]],
        )
        result = triangle_intersections(mesh)
        self.assertEqual(result["violation_count"], 1)
        xs = sorted(p[0] for p in result["pairs"][0]["segment_points"])
        np.testing.assert_allclose(xs, [0.2, 0.7])
        self.assertEqual(result['coverage_reasons'], [])

    def test_late_violation_has_priority_over_early_point_contact(self):
        mesh = MeshData(
            [[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 0], [-1, 0, 0], [0, -1, 0],
             [10, 0, 0], [12, 0, 0], [10, 2, 0], [11, 1, -1], [11, 1, 1]],
            [[0, 1, 2], [3, 4, 5], [6, 7, 8], [6, 9, 10]],
        )
        for limit in (1, 2, 200):
            report = verify_mesh(mesh, options={"max_pairs": limit})
            result = report["metrics"]["intersections"]
            self.assertEqual(result["candidate_count"], 2)
            self.assertEqual(result["violation_count"], 1)
            self.assertEqual(result["coverage_reasons"], ["ambiguous_contacts"])
            self.assertTrue(result["search_complete"])
            self.assertEqual(result["truncated"], limit == 1)
            self.assertEqual(report["checks"]["self_intersections"]["status"], "fail")
            self.assertEqual(result["face_index_base"], 0)
            witness = result["pairs"][0]
            self.assertTrue(witness["violation"])
            self.assertEqual(witness["faces"], [2, 3])
            self.assertEqual(witness["vertex_indices"], mesh.faces[2:].tolist())
            self.assertEqual(witness["shared_vertex_indices"], [6])

    def test_limited_coverage_distinguishes_budget_and_precision(self):
        mesh = MeshData([[0, 0, 0], [1, 0, 0], [0, 1, 0]], [[0, 1, 2]] * 3)
        broad = triangle_intersections(mesh, max_broadphase_tests=1)
        narrow = triangle_intersections(mesh, max_tests=1)
        self.assertEqual(broad["coverage_reasons"], ["broadphase_budget"])
        self.assertEqual(narrow["coverage_reasons"], ["narrowphase_budget"])
        skinny = MeshData([[0, 0, 0], [1, 0, 0], [0.5, 8e-8, 0]], [[0, 1, 2]])
        result = triangle_intersections(skinny)
        self.assertTrue(result["search_complete"])
        self.assertEqual(result["coverage"], "limited")
        self.assertEqual(result["coverage_reasons"], ["numerical_resolution"])


if __name__ == "__main__":
    unittest.main()
