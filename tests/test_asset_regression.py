"""Public-asset pins, independent intent pairs and full offline output evidence."""

import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from benchmarks.asset_regression import run


class AssetRegressionTests(unittest.TestCase):
    def test_pinned_assets_and_fixed_corpus_are_repeatable(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            cases, labels = run.prepare(root / "first")
            again, again_labels = run.prepare(root / "second")
            self.assertEqual(cases, again)
            self.assertEqual(labels, again_labels)
            self.assertEqual(len(cases), 16)
            by_id = {case["id"]: case for case in cases}
            for left, right in (("intentional-opening", "missing-cap"),
                                ("separate-parts", "unwanted-fragment")):
                self.assertEqual(by_id[left]["sha256"], by_id[right]["sha256"])
                self.assertNotEqual(by_id[left]["constraints"], by_id[right]["constraints"])
            self.assertEqual(len([label for label in labels if label["source_kind"] == "external"]), 5)
            for label in labels:
                if label["source_kind"] == "external":
                    self.assertIn(label["provenance"]["license"], ("CC0-1.0", "CC-BY-4.0"))
                    self.assertEqual(len(label["provenance"]["source_sha256"]), 64)

    def test_changed_public_asset_is_rejected_before_evaluation(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            shutil.copytree(run.HERE / "assets", root / "assets")
            path = root / "assets/box.json"
            path.write_bytes(path.read_bytes() + b" ")
            with patch.object(run, "HERE", root), self.assertRaisesRegex(ValueError, "Pinned public geometry changed"):
                run.external_assets()

    def test_full_suite_preserves_intent_and_independently_checks_outputs(self):
        with tempfile.TemporaryDirectory(prefix="private-regression-") as temp:
            folder = Path(temp) / "new"
            report = run.run(folder)
            summary = report["summary"]
            self.assertEqual(summary["passed_expectations"], 16)
            self.assertEqual(summary["inputs_unchanged"], 16)
            self.assertEqual(summary["false_acceptance"]["count"], 0)
            self.assertEqual(summary["healthy_alteration"]["count"], 0)
            self.assertEqual(summary["verified_repair"], {"count": 2, "total": 2, "rate": 1.0})
            self.assertGreater(summary["needs_review"]["count"], 0)
            self.assertEqual(report["by_source"]["external"]["cases"], 5)
            rows = {row["id"]: row for row in report["cases"]}
            self.assertEqual(rows["intended-cavity"]["auto_status"], "needs_review")
            self.assertTrue(rows["intended-cavity"]["candidate_unchanged"])
            self.assertEqual(rows["box-reindexed-reference"]["verification"], "pass")
            self.assertNotIn("private-regression-", (folder / "results.json").read_text())
            self.assertEqual(json.loads((folder / "results.json").read_text()), report)
            with self.assertRaises(FileExistsError):
                run.run(folder)

    def test_errors_cannot_count_as_successful_repairs(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(
            run, "auto_repair", side_effect=RuntimeError("private path")
        ):
            report = run.run(Path(temp) / "errors", smoke=True)
            self.assertEqual(report["summary"]["cases"], 6)
            self.assertEqual(report["summary"]["errors"], 6)
            self.assertEqual(report["summary"]["passed_expectations"], 0)
            self.assertEqual(report["summary"]["verified_repair"]["count"], 0)
            self.assertNotIn("private path", json.dumps(report))

    def test_a_claimed_verified_export_must_match_the_independent_oracle(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            wrong = root / "wrong.npz"
            run.write_mesh(wrong, run.tetra())
            claimed = {"status": "ready", "reason": "exported", "export_verified": True,
                       "output_path": str(wrong)}
            with patch.object(run, "auto_repair", return_value=claimed):
                report = run.run(root / "bad-exports", smoke=True)
            duplicate = next(row for row in report["cases"] if row["id"] == "box-duplicate")
            self.assertTrue(duplicate["export_verified"])
            self.assertFalse(duplicate["independent_reference_match"])
            self.assertFalse(duplicate["auto_success"])
            self.assertEqual(report["summary"]["verified_repair"]["count"], 0)
            self.assertGreater(report["summary"]["false_acceptance"]["count"], 0)


if __name__ == "__main__":
    unittest.main()
