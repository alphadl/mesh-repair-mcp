"""Guard the published GLB cohort, attribution and handoff rules without downloading models."""
from copy import deepcopy
import json
import unittest

from benchmarks.glb1000 import recount
from benchmarks.glb1000.build_page import build


class MatchedExports(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = json.loads((recount.HERE / "report.json").read_bytes())
        cls.rows = cls.report["rows"]
        cls.checks = cls.report["checks"]

    def test_ledger_and_explorer(self):
        self.assertEqual(recount.audit(self.rows, self.checks), self.report)
        page = build(self.report)
        self.assertIn('href="#file-044"', page)
        self.assertIn('href="#file-087"', page)
        self.assertNotIn("@@", page)

    def test_incomplete_matrix_and_wrong_source(self):
        with self.assertRaises(ValueError):
            recount.audit(self.rows[:-1], self.checks)
        rows = list(self.rows)
        rows[0] = dict(rows[0], sha256="0" * 64)
        with self.assertRaises(ValueError):
            recount.audit(rows, self.checks)

    def test_fidelity_and_format_holds_cannot_be_promoted(self):
        for idx in (44, 87):
            row = dict(self.rows[idx], status="ready", blockers=[], route="seam")
            check = next(c for c in self.checks if c["id"] == idx)
            with self.subTest(idx=idx), self.assertRaises(ValueError):
                recount.audit_one(row, check)

    def test_replay_and_format_required(self):
        row = deepcopy(next(r for r in self.rows if r["route"] == "untangle"))
        check = next(c for c in self.checks if c["id"] == row["id"])
        with self.assertRaises(ValueError):
            recount.audit_one(row, None)
        with self.assertRaises(ValueError):
            recount.audit_one(row, dict(check, cgal_after=1))
        row["validation"]["render.glb"]["truncated"] = True
        with self.assertRaises(ValueError):
            recount.audit_one(row, check)
