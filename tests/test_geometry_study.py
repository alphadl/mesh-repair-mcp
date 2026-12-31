"""Keep the published totals tied to the original 100 source hashes."""

from pathlib import Path
import unittest

from benchmarks.generated.recount_geometry import recount


class TestGeometryStudy(unittest.TestCase):
    def test_geometry_replay(self):
        folder = Path(__file__).resolve().parents[1] / "benchmarks" / "generated"
        result = recount(folder, folder / "geometry-0.13.0.json")
        self.assertEqual(result["groups"], {
            "other needs_review": 48, "residual needs_review": 15,
            "screened failed": 12, "screened ready": 25,
        })
        self.assertEqual(dict(result["counts"]), {
            "fully_checked": 37, "sampled_before": 37888, "checked_pairs": 313224,
            "uv_splits": 313223, "intersection_failures": 12, "renders": 38,
            "textures": 76, "corrections": 34, "geometry": 25,
            "faces": 2020648, "ready_pairs": 217713,
        })
