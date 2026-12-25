"""Fail-closed host tests; real geometry lives in cad_acceptance_demo.py."""

import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from cad_acceptance_demo import PLATE_CHECKS, Reply, delivery_allowed, envelope, require_refusal


class DeliveryGateTests(unittest.TestCase):
    def setUp(self):
        self.ready = {
            "status": "ready", "failed_checks": [],
            "checks": {name: {"status": "pass"} for name in PLATE_CHECKS},
            "unknown_checks": [], "review_reasons": [],
        }

    def test_tool_success_and_accepted_edit_are_insufficient(self):
        for status in ("failed", "needs_review", "unknown", None):
            with self.subTest(status=status):
                result = self.ready | {"status": status, "edit_status": "accepted", "isError": False}
                self.assertFalse(delivery_allowed(result))

    def test_incomplete_or_contradictory_evidence_never_delivers(self):
        for key in ("failed_checks", "unknown_checks", "review_reasons"):
            with self.subTest(key=key):
                self.assertFalse(delivery_allowed(self.ready | {key: ["unresolved"]}))
                missing = copy.deepcopy(self.ready)
                missing.pop(key)
                self.assertFalse(delivery_allowed(missing))
        self.assertFalse(delivery_allowed(self.ready | {"error": {"code": "execution_error"}}))
        self.assertFalse(delivery_allowed({}))
        self.assertTrue(delivery_allowed(self.ready))

    def test_all_contract_checks_must_be_present_and_pass(self):
        checks = dict(self.ready["checks"])
        checks.pop("holes")
        for extra in ({}, {"holes": {"status": "fail"}}, {"holes": {"status": "unknown"}},
                      {"holes": None}, {"holes": {"status": "pass"}, "additional": {"status": "fail"}}):
            self.assertFalse(delivery_allowed(self.ready | {"checks": checks | extra}))
        self.assertFalse(delivery_allowed(self.ready | {"isError": True}))

    def test_refusal_requires_the_expected_error(self):
        failed = {"error": {"code": "delivery_failed"}}
        require_refusal(Reply(failed, True), "delivery_failed")
        require_refusal(Reply(failed, None), "delivery_failed")
        for reply in (Reply(failed, False), Reply({"error": {"code": "worker_failed"}}, True),
                      Reply(self.ready, True)):
            with self.assertRaises(ValueError):
                require_refusal(reply, "delivery_failed")

    def test_envelope_preserves_tool_and_domain_errors_separately(self):
        body = {"status": "failed"}
        text = [{"type": "text", "text": json.dumps(body)}]
        for content in ({"content": text}, {"structuredContent": body}):
            reply = envelope(content | {"isError": False})
            self.assertFalse(reply.has_error)
            self.assertFalse(delivery_allowed(reply.data))
            self.assertTrue(envelope(content | {"isError": True}).has_error)
            with self.assertRaises(ValueError):
                envelope(content)

    def test_dangling_output_symlink_is_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "target"
            link = Path(folder) / "link"
            try:
                link.symlink_to(target, target_is_directory=True)
            except OSError as exc:
                self.skipTest(str(exc))
            result = subprocess.run(
                [sys.executable, str(Path(__file__).with_name("cad_acceptance_demo.py")), "--out", str(link)],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(result.returncode, 2)
            self.assertTrue(link.is_symlink())
            self.assertFalse(target.exists())

    def test_existing_output_directory_is_never_reused(self):
        with tempfile.TemporaryDirectory() as folder:
            sentinel = Path(folder) / "unchanged.txt"
            sentinel.write_text("keep me", encoding="utf-8")
            result = subprocess.run(
                [sys.executable, str(Path(__file__).with_name("cad_acceptance_demo.py")), "--out", folder],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(result.returncode, 2)
            self.assertIn("already exists", result.stderr)
            self.assertEqual(sentinel.read_text(encoding="utf-8"), "keep me")
            self.assertEqual([path.name for path in Path(folder).iterdir()], ["unchanged.txt"])


if __name__ == "__main__":
    unittest.main()
