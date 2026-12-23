"""Fail-closed host tests; real geometry lives in cad_acceptance_demo.py."""

import copy
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from cad_acceptance_demo import delivery_allowed


class DeliveryGateTests(unittest.TestCase):
    def setUp(self):
        self.ready = {
            "status": "ready", "failed_checks": [],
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
