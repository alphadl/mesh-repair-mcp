"""A CLI success for review must never be displayed as a closed-solid pass."""

import io
import json
from contextlib import redirect_stdout
from pathlib import Path
import tempfile
import unittest

from agentic_mesh.interfaces import main
from benchmarks.agent_delivery.cases import textured


class ReviewReportTests(unittest.TestCase):
    def test_review_report_in_both_languages(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            source = root / "example.glb"
            raw = textured([0, 0, 1, 2, 1, 0])
            source.write_bytes(raw)
            for lang, labels in [
                ("en", ("Review only", "Remaining flags", "Reopened copy")),
                ("zh", ("仅供审阅", "残留风险", "回读副本")),
            ]:
                stdout = io.StringIO()
                with redirect_stdout(stdout):
                    code = main(["glb", str(source), "--review", "--json", "--lang", lang])
                self.assertEqual(code, 0)
                result = json.loads(stdout.getvalue())
                self.assertEqual(result["delivery_status"], "needs_review")
                candidate = result["candidate"]
                self.assertEqual((candidate["removed_zero_area"], candidate["removed_duplicates"]), (1, 1))
                html = Path(result["report_html"]).read_text(encoding="utf-8")
                for phrase in (*labels, candidate["sha256"], "needs_review"):
                    self.assertIn(phrase, html)
                self.assertNotIn(str(root), html)
                self.assertEqual(source.read_bytes(), raw)

    def test_conflicting_modes_leave_no_report(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            source = root / "input.glb"
            source.write_bytes(textured())
            stdout = io.StringIO()
            with redirect_stdout(stdout):
                code = main(["glb", str(source), "--review", "--strict", "--json"])
            self.assertEqual(code, 2)
            self.assertEqual(json.loads(stdout.getvalue())["status"], "error")
            self.assertEqual(list(root.iterdir()), [source])
