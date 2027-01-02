import unittest
from pathlib import Path

from mesh_repair.viewer import _error_and_tolerance, page, panel_summary


def report(error, tolerance):
    return {
        "status": "failed",
        "scope": "declared_geometry",
        "fingerprint": "a" * 40,
        "failed_checks": ["holes"],
        "unknown_checks": [],
        "topology": {"num_faces": 12, "boundary_edges": 0},
        "checks": {
            "holes": {
                "status": "failed", "measured_spacing": 40.05,
                "spacing_status": "fail",
                "spacing_error": error,
                "spacing_tolerance": tolerance,
                "measurements": [],
            }
        },
    }


class ErrorToleranceFormatting(unittest.TestCase):
    def test_near_miss_values_are_distinguishable_everywhere(self):
        self.assertEqual(_error_and_tolerance(0.050004, 0.05), ("0.050004", "0.05"))
        panel = panel_summary(report(0.050004, 0.05), Path("run-1"))
        self.assertIn("Abs. error=0.050004", panel)
        self.assertIn("Tolerance=0.05", panel)
        html = page(Path("part.stl"), None, report(0.050004, 0.05))
        self.assertIn("Absolute error<b>0.050004</b>", html)
        self.assertIn("Tolerance<b>0.05</b>", html)

    def test_equal_and_ordinary_values_stay_compact(self):
        self.assertEqual(_error_and_tolerance(0.05, 0.05), ("0.05", "0.05"))
        self.assertEqual(_error_and_tolerance(0.08, 0.05), ("0.08", "0.05"))


if __name__ == "__main__":
    unittest.main()
