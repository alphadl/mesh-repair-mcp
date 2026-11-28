"""Real Blender-backed ray-thickness candidate checks, never global certificates."""

from __future__ import annotations
from pathlib import Path
import sys, unittest, importlib.util, json
from unittest.mock import patch

HAS_BPY = importlib.util.find_spec("bpy") is not None
if HAS_BPY:
    import bpy, bmesh, numpy as np
    from mesh_repair_advanced.models import MeshData
    from mesh_repair_advanced.verification import verify_mesh, triangle_intersections


@unittest.skipUnless(HAS_BPY, "requires Blender Python")
class BlenderVerificationTests(unittest.TestCase):
    def box(self, thickness=2):
        bm = bmesh.new()
        try:
            bmesh.ops.create_cube(bm, size=2)
            for v in bm.verts:
                v.co.z *= thickness / 2
            bmesh.ops.triangulate(bm, faces=list(bm.faces))
            bm.verts.index_update()
            return MeshData(
                np.asarray([v.co[:] for v in bm.verts]),
                np.asarray([[v.index for v in f.verts] for f in bm.faces]),
            )
        finally:
            bm.free()

    def test_thickness_is_an_actual_opposed_surface_ray_distance(self):
        report = verify_mesh(
            self.box(0.25), options={"min_thickness": 0.5, "surface_samples": 64}
        )
        thickness = report["metrics"]["wall_thickness"]
        self.assertEqual(thickness["coverage"], "sampled")
        self.assertAlmostEqual(thickness["min_ray_distance"], 0.25, places=5)
        self.assertEqual(report["checks"]["minimum_thickness"]["status"], "fail")
        self.assertGreater(len(thickness["ray_candidates"]), 0)
        json.dumps(report, allow_nan=False)

    def test_positive_ray_samples_never_certify_global_wall_minimum(self):
        report = verify_mesh(
            self.box(0.25), options={"min_thickness": 0.1, "surface_samples": 64}
        )
        self.assertEqual(report["checks"]["minimum_thickness"]["status"], "unknown")
        self.assertTrue(report["checks"]["minimum_thickness"]["sampled_pass"])
        self.assertEqual(report["status"], "unknown")

    def test_open_surface_does_not_invent_wall_thickness(self):
        mesh = self.box()
        mesh.faces = mesh.faces[:-2]
        report = verify_mesh(mesh, options={"min_thickness": 0.1})
        self.assertEqual(report["metrics"]["wall_thickness"]["coverage"], "unavailable")
        self.assertIsNone(report["metrics"]["wall_thickness"]["min_ray_distance"])
        self.assertEqual(report["checks"]["minimum_thickness"]["status"], "unknown")

    def test_shared_edge_cube_surface_is_not_self_crossing(self):
        result = triangle_intersections(self.box())
        self.assertEqual(result["violation_count"], 0)
        self.assertEqual(result["coverage"], "complete_float")

    def test_bvh_and_sweep_agree_on_shared_and_coplanar_cases(self):
        from mesh_repair_advanced.models import MeshData

        crossing = MeshData(
            np.array([[0.0, 0, 0], [2, 0, 0], [0, 2, 0], [1, 1, 1], [1, 1, -1]]),
            np.array([[0, 1, 2], [0, 3, 4]]),
        )
        overlap = MeshData(
            np.array([[0.0, 0, 0], [2, 0, 0], [0, 2, 0], [2, 2, 0]]),
            np.array([[0, 1, 2], [0, 1, 3]]),
        )
        for mesh in (self.box(), crossing, overlap):
            fast = triangle_intersections(mesh)
            with patch(
                "mesh_repair_advanced.verification.importlib.util.find_spec",
                return_value=None,
            ):
                slow = triangle_intersections(mesh)
            self.assertEqual(fast["broadphase"], "blender_bvh_padded_bounding_spheres")
            self.assertEqual(fast["violation_count"], slow["violation_count"])
            self.assertEqual(fast["candidate_count"], slow["candidate_count"])
            self.assertEqual(fast["coverage"], slow["coverage"])

    def test_precision_fallback_and_budget_do_not_hide_crossings(self):
        for scale, translation, tolerance in [(1e-4, 1e6, 1e-10), (1.0, 1e9, 1e-8)]:
            mesh = MeshData(
                np.array([[0.0, 0, 0], [2, 0, 0], [0, 2, 0], [1, 1, 1], [1, 1, -1]])
                * scale
                + translation,
                np.array([[0, 1, 2], [0, 3, 4]]),
            )
            result = triangle_intersections(mesh, tolerance=tolerance)
            with patch(
                "mesh_repair_advanced.verification.importlib.util.find_spec",
                return_value=None,
            ):
                sweep = triangle_intersections(mesh, tolerance=tolerance)
            self.assertTrue(result["bvh_precision_fallback"])
            self.assertEqual(result["violation_count"], sweep["violation_count"])
            self.assertEqual(result["violation_count"], 1)
            self.assertEqual(result["coverage"], "limited")
        limited = triangle_intersections(self.box(), max_tests=1)
        self.assertEqual(limited["coverage"], "limited")
        self.assertTrue(limited["truncated"])


if __name__ == "__main__":
    result = unittest.TextTestRunner(verbosity=2).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(BlenderVerificationTests)
    )
    if not result.wasSuccessful():
        raise RuntimeError("Blender verification tests failed")
