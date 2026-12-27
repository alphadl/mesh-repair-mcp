"""Keep the same face-pair limits while proving separation higher in the tree."""

import json
from pathlib import Path
import unittest

import numpy as np

from agentic_mesh.io import load_mesh
from mesh_repair_advanced.intersection_index import box_pairs
from mesh_repair_advanced.models import MeshData
from mesh_repair_advanced.verification import triangle_intersections, verify_mesh

ROOT = Path(__file__).resolve().parents[1]


class CoverageTests(unittest.TestCase):
    def test_collar_with_fixed_budget_has_complete_evidence(self):
        source = load_mesh(ROOT / "examples/meshes/repair-gallery/missing-collar/after.obj")
        mesh = MeshData(source.points, source.triangles)
        constraints = {"require_closed": True, "expected_genus": 1, "expected_components": 1}
        full = verify_mesh(mesh, options=constraints)
        full_search = full["metrics"]["intersections"]
        self.assertGreater(full_search["broadphase_pairs_examined"], 6000)
        self.assertEqual(full_search["leaf_parent_tests"], 0)
        result = verify_mesh(mesh, options={**constraints, "max_broadphase_tests": 6000})
        search = result["metrics"]["intersections"]
        self.assertEqual(result["status"], "pass")
        self.assertEqual(search["coverage"], "complete_float")
        self.assertLessEqual(search["broadphase_pairs_examined"], 6000)
        self.assertGreater(search["leaf_parent_tests"], 0)
        self.assertLessEqual(search["leaf_parent_tests"], search["internal_box_tests"])
        for key in ("tested_pairs", "fast_rejections", "pairs"):
            self.assertEqual(search[key], full_search[key])
        stopped = triangle_intersections(mesh, max_broadphase_tests=500)
        self.assertEqual(stopped["broadphase_pairs_examined"], 500)
        self.assertLessEqual(stopped["leaf_parent_tests"], 4 * 500)
        self.assertEqual(stopped["coverage_reasons"], ["broadphase_budget"])

    def test_public_asset_retains_all_crossing_witnesses(self):
        source = ROOT / "benchmarks/asset_regression/assets/avocado.json"
        data = json.loads(source.read_text(encoding="utf-8"))
        mesh = MeshData(data["vertices"], data["faces"])
        full = triangle_intersections(mesh)
        bounded = triangle_intersections(mesh, max_broadphase_tests=6000)
        self.assertEqual(bounded["coverage"], "complete_float")
        self.assertGreater(bounded["violation_count"], 0)
        for key in ("violation_count", "uncertain_pairs", "tested_pairs", "pairs"):
            self.assertEqual(bounded[key], full[key])

    def test_pruning_matches_brute_force_with_odd_leaves_and_tolerance_ties(self):
        rng = np.random.default_rng(308)
        count, tolerance = 523, 0.125
        low = rng.integers(0, 25, (count, 3)).astype(float)
        high = low + rng.uniform(0, 2, low.shape)
        low[:4] = [[-2, 0, 0], [-1, 0, 0], [-2, 1, 0], [-1, 1, 0]]
        high[:4] = low[:4] + [1 - tolerance, 1 - tolerance, 0]
        a, b = np.triu_indices(count, k=1)
        hits = (high[a] >= low[b] - tolerance).all(axis=1)
        hits &= (high[b] >= low[a] - tolerance).all(axis=1)
        state = {"examined": 0, "stopped": False}
        pairs = [
            pair for left, right in box_pairs(low, high, tolerance, 10000, state)
            for pair in zip(left, right)
        ]
        self.assertFalse(state["stopped"])
        self.assertGreater(state["leaf_parent_tests"], 0)
        self.assertCountEqual(pairs, zip(a[hits], b[hits]))

    def test_only_unused_coordinates_are_excluded_from_resolution(self):
        vertices = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [1e12, 0, 0]])
        unused = MeshData(vertices, [[0, 1, 2]])
        active = MeshData(vertices, [[0, 1, 2], [1, 3, 2]])
        self.assertEqual(triangle_intersections(unused)["coverage"], "complete_float")
        self.assertIn("numerical_resolution", triangle_intersections(active)["coverage_reasons"])


if __name__ == "__main__":
    unittest.main()
