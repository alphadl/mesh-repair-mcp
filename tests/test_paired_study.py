"""Checks for the paired comparison embedded in the bilingual verification page."""

import json
import unittest

from benchmarks.generated.study import PAIRED, check_paired


class PairedStudyTest(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(PAIRED.read_text(encoding="utf-8"))

    def test_published_pair(self):
        check_paired(self.data)

    def test_mismatched_hashes(self):
        case = self.data["arms"][1]["cases"][0]
        for field in ("input_sha256", "request_sha256"):
            with self.subTest(field=field):
                original = case[field]
                case[field] = f"{int(original, 16) ^ 1:064x}"
                with self.assertRaisesRegex(ValueError, "Paired mcp task 01"):
                    check_paired(self.data)
                case[field] = original

    def test_incomplete_arm(self):
        self.data["arms"][1]["cases"].pop()
        with self.assertRaisesRegex(ValueError, "Mismatched paired trial"):
            check_paired(self.data)

    def test_incorrect_score_and_denominator(self):
        metrics = self.data["arms"][0]["metrics"]
        for name, field in (("completion", "count"), ("verified_repair", "total"),
                            ("correct_withholding", "total"), ("false_acceptance", "count")):
            with self.subTest(name=name):
                metrics[name][field] += 1
                with self.assertRaisesRegex(ValueError, name):
                    check_paired(self.data)
                metrics[name][field] -= 1

    def test_mismatched_candidate_or_tool_trace(self):
        arm = self.data["arms"][1]
        case = next(row for row in arm["cases"] if row["id"] == "02")
        audit = case["trace"][0]
        for key, wrong in (("candidate_sha256", "0" * 64), ("tool", "other_tool")):
            with self.subTest(key=key):
                original = audit[key]
                audit[key] = wrong
                with self.assertRaisesRegex(ValueError, "Paired mcp task 02"):
                    check_paired(self.data)
                audit[key] = original

    def test_changed_character_count(self):
        self.data["arms"][0]["cases"][0]["script_chars"] += 1
        with self.assertRaisesRegex(ValueError, "Paired summary changed"):
            check_paired(self.data)
