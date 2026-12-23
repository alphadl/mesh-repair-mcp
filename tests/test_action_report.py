"""Run the same isolated checker and summary writer as the composite action."""

from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from agentic_mesh.plate_demo import CONTRACT, plate, plate_faces, write_stl


REPORT = Path(__file__).resolve().parents[1] / "scripts" / "action_report.py"


class ActionReportTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def check(self, triangles, drawing, status, code, *, preview=False):
        mesh = self.root / "-my part.stl"
        contract = self.root / "requirements file.json"
        if triangles is not None:
            write_stl(mesh, triangles)
            original = mesh.read_bytes()
        if drawing is not None:
            contract.write_bytes(json.dumps(drawing).encode())
        summary = self.root / "summary.md"
        outputs = self.root / "outputs"
        env = dict(
            os.environ,
            RUNNER_TEMP=str(self.root),
            GITHUB_STEP_SUMMARY=str(summary),
            GITHUB_OUTPUT=str(outputs),
            STL_PATH=mesh.name
            if triangles is not None
            else "<svg>::error::x\n##[error].stl",
            CONTRACT_PATH=contract.name if drawing is not None else "",
            UPLOAD="true",
            PREVIEW=str(preview),
        )
        run = subprocess.run(
            [sys.executable, "-I", str(REPORT)],
            env=env,
            cwd=self.root,
            capture_output=True,
            check=True,
        )
        self.assertNotIn(b"::error", run.stdout)
        self.assertNotIn(b"##[error", run.stdout)
        values = dict(
            line.split("=", 1)
            for line in outputs.read_text(encoding="utf-8").splitlines()
        )
        self.assertEqual(values["verdict"], status)
        self.assertEqual(values["exit-code"], str(code))
        folder = Path(values["report-dir"])
        self.assertEqual(folder.parent, self.root.resolve())
        self.assertEqual(values["artifact-name"], folder.name)
        report = folder / "report.json"
        self.assertEqual(str(report), values["report-path"])
        data = json.loads(report.read_bytes())
        self.assertEqual(data, json.loads(run.stdout))
        self.assertEqual(data["status"], status)
        if triangles is not None:
            self.assertEqual(mesh.read_bytes(), original)
        files = {"report.json", "report.html"}
        if preview:
            files.add("preview.html")
        self.assertEqual({p.name for p in folder.iterdir()}, files)
        html = (folder / "report.html").read_text(encoding="utf-8")
        self.assertEqual('href="preview.html"' in html, preview)
        self.assertIn('href="report.json"', html)
        self.assertNotIn("<script", html)
        return summary.read_text(encoding="utf-8"), html

    def test_nominal_without_geometry_publication(self):
        summary, html = self.check(plate(), CONTRACT, "ready", 0)
        self.assertIn("| Size X | 60 ± 0.001 | 60 | 0 | pass |", summary)
        self.assertRegex(summary, r"Hole spacing \| 40 ± 0.05 \| 40 \| .*\| pass \|")
        self.assertIn("Declared checks passed", html)

    def test_geometry_only_never_claims_drawing_pass(self):
        summary, _ = self.check(plate(), None, "ready", 0)
        self.assertIn("Supply a drawing contract", summary)
        self.assertNotIn("Hole spacing", summary)

    def test_shifted_centers_pass_individually_but_fail_as_pair(self):
        triangles = plate_faces(
            [60, 40, 6], [(-20.04, 0, 2.5), (20.04, 0, 2.5)], split=0
        )
        summary, html = self.check(triangles, CONTRACT, "failed", 1, preview=True)
        self.assertIn("Hole spacing | 40 ± 0.05 | 40.08", summary)
        centers = [s for s in summary.splitlines() if "XY center" in s]
        self.assertEqual(len(centers), 2)
        self.assertTrue(all(row.endswith("| pass |") for row in centers))
        self.assertIn("Check the hole pitch", html)

    def test_matching_count_does_not_hide_unmeasurable_bores(self):
        triangles = plate()
        # Elliptical openings still have two loops, but no circular diameter.
        inside = abs(triangles[:, :, 1]) < 3
        triangles[:, :, 1][inside] *= 0.8
        summary, _ = self.check(triangles, CONTRACT, "needs_review", 3)
        self.assertIn("| Hole count | 2 | 2 | 0 | pass |", summary)
        self.assertIn(
            "| Hole measurements | Measurable bores | Unavailable | — | unknown |",
            summary,
        )

    def test_pin_failure_does_not_mark_diameter_as_failed(self):
        drawing = deepcopy(CONTRACT)
        drawing["expected_holes"][0].update(pin_diameter=4.9, min_radial_clearance=0.1)
        summary, _ = self.check(plate(), drawing, "failed", 1)
        self.assertRegex(summary, r"Hole 1 · fitted Ø .*\| pass \|")
        self.assertRegex(summary, r"Hole 1 · Ø4.9 pin gap .*\| fail \|")
        self.assertIn("export tessellation", summary)

    def test_limited_coverage_blocks_delivery(self):
        summary, html = self.check(plate(), {"max_tests": 1}, "needs_review", 3)
        self.assertIn("Partial search", summary)
        self.assertIn("Hold delivery", html)

    def test_invalid_contract_is_an_error_without_implicit_fallback(self):
        summary, _ = self.check(plate(), {"unknown": 4}, "error", 2)
        self.assertNotIn("passed", summary)

    def test_errors_reported_before_gate_without_rendering_input(self):
        summary, html = self.check(None, None, "error", 2)
        for rendered in (summary, html):
            self.assertIn("STL check · error", rendered)
            self.assertNotIn("<svg>", rendered)
            self.assertNotIn("::error", rendered)
            self.assertNotIn("##[error", rendered)


if __name__ == "__main__":
    unittest.main()
