import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location("check_ci_evidence", Path(__file__).resolve().parents[1] / "scripts/check_ci_evidence.py")
gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate)


class ReleaseGateTests(unittest.TestCase):
    def test_full_success_is_required(self):
        jobs = [{"name": name, "conclusion": "success"} for name in gate.REQUIRED]
        self.assertTrue(gate.complete(jobs))
        for status in ("skipped", "failure", "cancelled", None):
            with self.subTest(status=status):
                self.assertFalse(gate.complete([*jobs[:-1], {**jobs[-1], "conclusion": status}]))
        self.assertFalse(gate.complete(jobs[:-1]))

    def test_documentation_success_is_not_release_evidence(self):
        self.assertFalse(gate.complete([
            {"name": "changes", "conclusion": "success"},
            {"name": "verified", "conclusion": "success"},
        ]))


if __name__ == "__main__":
    unittest.main()
