"""Regression tests for the evidence behind the bilingual adoption table."""

import json
import unittest

from benchmarks.agent_delivery.adoption import ADOPTION, matched, requested, validate


class AdoptionStudyTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(ADOPTION.read_text(encoding="utf-8"))

    def test_recount_all_arms(self):
        validate(self.data)

    def test_same_input_and_request_in_followups(self):
        for field in ("input_sha256", "request_sha256"):
            row = self.data["auto"][0]
            original = row[field]
            row[field] = "0" * 64
            with self.assertRaisesRegex(ValueError, "auto 01"):
                validate(self.data)
            row[field] = original

    def test_inspection_and_failed_attempt_cannot_earn_delivery(self):
        result = self.data["startup"][0]["after"]
        candidate = next(e for e in result["trace"] if "candidate_sha256" in e)
        self.assertTrue(matched(result))
        self.assertFalse(requested(dict(candidate, mode="inspect")))
        for edit in ({"mode": "inspect"}, {"original": False}, {"error": True},
                     {"export_verified": False}, {"delivery_present": True},
                     {"candidate_sha256": "0" * 64}, {"status": "needs_review"}):
            with self.subTest(edit=edit):
                self.assertFalse(matched(dict(result, trace=[candidate | edit])))
        self.assertFalse(matched(dict(result, correct=False)))
        candidate["candidate_sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "startup after totals"):
            validate(self.data)

    def test_missing_attempt_or_wrong_denominator(self):
        self.data["auto"].pop()
        with self.assertRaisesRegex(ValueError, "incomplete comparison"):
            validate(self.data)

    def test_retries_count_once(self):
        summary = self.data["summary"]["startup"]["after"]
        self.assertEqual(summary["stl_attempted"], 3)
        summary["stl_attempted"] += 1
        with self.assertRaisesRegex(ValueError, "startup after totals"):
            validate(self.data)
