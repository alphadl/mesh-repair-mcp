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

    def test_supplemental_checks(self):
        from hashlib import sha256
        import json

        folder = Path(__file__).resolve().parents[1] / "benchmarks" / "generated"
        ledger = (folder / "geometry-0.13.0.json").read_text(encoding="utf-8").encode("utf-8")
        rows = json.loads(ledger)["rows"]
        views = json.loads((folder / "views-0.13.0.json").read_bytes())
        solids = json.loads((folder / "solids-0.13.0.json").read_bytes())
        for replay, key in ((views, "render"), (solids, "geometry")):
            self.assertEqual(replay["ledger_sha256"], sha256(ledger).hexdigest())
            self.assertEqual([r["id"] for r in replay["rows"]], [r["id"] for r in rows if r[key]])
        self.assertEqual((views["pairs"], views["comparisons"], views["changed_pixels"]), (38, 228, 0))
        self.assertEqual(len(views["directions"]), 6)
        for item in views["rows"]:
            self.assertTrue(item["baseline_matches_ledger"])
            self.assertEqual(set(item["views"]), set(views["directions"]))
            for shot in item["views"].values():
                self.assertGreater(shot["opaque_pixels"], 100)
                self.assertEqual(shot["changed_pixels"], 0)
                self.assertEqual(shot["source_rgba"], shot["copy_rgba"])
        thin = []
        for item in solids["rows"]:
            self.assertTrue(item["watertight"] and item["winding_consistent"] and item["same_triangles"])
            record = rows[item["id"]]
            self.assertEqual(item["faces"], record["geometry"]["faces"])
            self.assertEqual(item["indexed_boundary_before"], 2 * record["seams"]["checked_pairs"])
            extent = item["world_bounds_extent"]
            self.assertEqual(item["shortest_over_longest"], min(extent) / max(extent))
            if item["shortest_over_longest"] < 0.002:
                thin.append(item["id"])
        self.assertEqual(thin, [10, 28, 43, 52])


class TestLocalRepairStudy(unittest.TestCase):
    def test_repair_replay_and_fidelity_gate(self):
        import json
        from benchmarks.generated.untangle_recount import summarize

        folder = Path(__file__).resolve().parents[1] / "benchmarks" / "generated"
        data = json.loads((folder / "untangle.json").read_bytes())
        result = summarize(data)
        self.assertEqual(result, data["summary"])
        self.assertEqual(result["status"], dict(unchanged=25, verified=11, review=1, withheld=0))
        self.assertEqual(result["ready"], 36)
        self.assertEqual(result["before_pairs"], result["eliminated_pairs"])
        self.assertEqual(result["views"], 72)
        # A successful geometry check alone must never promote the outlier.
        next(row for row in data["rows"] if row["status"] == "review")["status"] = "verified"
        with self.assertRaises(ValueError):
            summarize(data)
