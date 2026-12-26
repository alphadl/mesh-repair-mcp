"""Exact index localization and selector tests, independent of Blender."""

from __future__ import annotations
import json
import unittest
import numpy as np
from mesh_repair_advanced.models import MeshData, BackendUnavailable
from mesh_repair_advanced.localization import (
    locate_defects,
    resolve_region,
    component_regions,
)


def tetra(offset=0):
    return MeshData(
        np.asarray([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]])
        + offset,
        np.asarray([[0, 2, 1], [0, 1, 3], [0, 3, 2], [1, 2, 3]]),
    )


class LocalizationTests(unittest.TestCase):
    def test_open_boundary_actual_indices_and_no_mutation(self):
        m = tetra()
        m.faces = m.faces[:-1]
        old = m.fingerprint()
        report = locate_defects(m, backend="numpy")
        self.assertEqual(report["diagnostics"]["boundary_edges"], 3)
        boundary = [r for r in report["regions"] if r["kind"] == "boundary_loop"]
        self.assertEqual(len(boundary), 1)
        self.assertEqual(set(boundary[0]["vertex_indices"]), {1, 2, 3})
        self.assertEqual(boundary[0]["edge_count"], 3)
        self.assertEqual(old, m.fingerprint())
        self.assertIs(report["self_intersections"]["detected"], False)
        self.assertTrue(report["self_intersections"]["verified"])
        json.dumps(report, allow_nan=False)

    def test_defect_output_limits_and_deterministic_region_ids(self):
        m = tetra()
        m.faces = m.faces[:-1]
        one = locate_defects(m, backend="numpy", limit=1)
        two = locate_defects(m, backend="numpy", limit=1)
        self.assertEqual(one["regions"][0]["id"], two["regions"][0]["id"])
        self.assertEqual(len(one["regions"][0]["vertex_indices"]), 1)
        self.assertTrue(one["regions"][0]["truncated"])
        self.assertIn("bounds", one["regions"][0]["selection"])
        selected = resolve_region(m, one["regions"][0]["selection"])
        self.assertGreaterEqual(len(selected["vertex_indices"]), 3)

    def test_degenerate_duplicate_and_nonmanifold_indices(self):
        m = tetra()
        m.faces = np.vstack([m.faces, m.faces[0], [[0, 0, 1]]])
        report = locate_defects(m, backend="numpy")
        duplicate = next(r for r in report["regions"] if r["kind"] == "duplicate_faces")
        degenerate = next(
            r for r in report["regions"] if r["kind"] == "degenerate_faces"
        )
        self.assertEqual(duplicate["face_indices"], [4])
        self.assertEqual(degenerate["face_indices"], [5])
        self.assertTrue(
            any(r["kind"] == "non_manifold_edges" for r in report["regions"])
        )

    def test_duplicate_vertices_have_coordinates_and_incident_faces(self):
        m = tetra()
        m.vertices = np.vstack([m.vertices, m.vertices[0]])
        report = locate_defects(m, backend="numpy")
        region = next(r for r in report["regions"] if r["kind"] == "duplicate_vertices")
        self.assertEqual(region["vertex_indices"], [0, 4])
        self.assertEqual(region["coordinates"], [[0.0, 0.0, 0.0], [0.0, 0.0, 0.0]])
        self.assertEqual(region["face_indices"], [0, 1, 2])

    def test_components_ordered_by_first_face_and_unused_last(self):
        a, b = tetra(), tetra(3)
        m = MeshData(
            np.vstack([a.vertices, b.vertices, [[90, 90, 90]]]),
            np.vstack([b.faces + 4, a.faces]),
        )
        groups = component_regions(m)
        self.assertEqual(groups[0]["face_indices"], [0, 1, 2, 3])
        self.assertEqual(groups[0]["vertex_indices"], [4, 5, 6, 7])
        self.assertEqual(groups[-1]["vertex_indices"], [8])
        self.assertEqual(
            resolve_region(m, {"component": 0})["vertex_indices"], [4, 5, 6, 7]
        )

    def test_selector_exact_faces_incident_faces_and_ring_expansion(self):
        m = tetra()
        result = resolve_region(m, {"face_indices": [0]})
        self.assertEqual(result["face_indices"], [0])
        self.assertEqual(len(result["affected_face_indices"]), 4)
        self.assertEqual(
            resolve_region(m, {"face_indices": [0], "rings": 1})["vertex_indices"],
            [0, 1, 2, 3],
        )
        result = resolve_region(
            m, {"bounds": {"min": [-0.1, -0.1, -0.1], "max": [0.1, 0.1, 0.1]}}
        )
        self.assertEqual(result["vertex_indices"], [0])
        self.assertEqual(len(result["face_indices"]), 3)

    def test_invalid_and_stale_selectors_rejected(self):
        m = tetra()
        for selector in (
            {},
            {"vertex_indices": []},
            {"vertex_indices": [True]},
            {"face_indices": [5]},
            {"component": -1},
            {"component": 0, "rings": 11},
            {"vertex_indices": [0], "face_indices": [0]},
            {"bounds": {"min": [0, 0, 0], "max": [float("nan"), 1, 1]}},
            {"vertex_indices": [0], "fingerprint": "old"},
        ):
            with self.subTest(selector=selector), self.assertRaises(ValueError):
                resolve_region(m, selector)
        with self.assertRaises(ValueError):
            locate_defects(m, limit=True)

    def test_pinched_vertex_is_localized(self):
        a, b = tetra(), tetra(3)
        m = MeshData(
            np.vstack([a.vertices, b.vertices[1:]]),
            np.vstack([a.faces, np.where(b.faces == 0, 0, b.faces + 3)]),
        )
        report = locate_defects(m, backend="numpy")
        bad = next(r for r in report["regions"] if r["kind"] == "non_manifold_vertices")
        self.assertIn(0, bad["vertex_indices"])


if __name__ == "__main__":
    unittest.main()
