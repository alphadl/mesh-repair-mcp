"""Test fixture semantics and the exact independent reference comparison."""

import csv
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from benchmarks.cad_verify import fixtures, run


class CadVerifyBench(unittest.TestCase):
    def test_fixed_drawings_and_deterministic_mutants(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            cases = run.generate(root / "a", fixtures.DESIGNS)
            self.assertEqual(cases, run.generate(root / "b", fixtures.DESIGNS))
            self.assertEqual(len({c["sha256"] for c in cases}), 30)
            for design in fixtures.DESIGNS:
                with self.subTest(name=design.name):
                    group = [c for c in cases if c["id"].split("/")[0] == design.name]
                    self.assertEqual(len(group), 3)
                    for case in group:
                        self.assertEqual(case["constraints"], design.drawing())
                    clean, repair, off = [
                        fixtures.decode((root / "a" / c["path"]).read_bytes())
                        for c in group
                    ]
                    self.assertTrue(fixtures.paired(clean))
                    self.assertTrue(fixtures.paired(off))
                    self.assertNotEqual(
                        fixtures.signature(clean), fixtures.signature(repair)
                    )

                    def surface(faces):
                        return {tuple(sorted(f)) for f in faces}

                    self.assertEqual(surface(clean), surface(repair))
                    self.assertNotEqual(surface(clean), surface(off))
                    axes = zip(*(point for f in clean for point in f))
                    for coords, dim in zip(axes, design.dimensions):
                        self.assertAlmostEqual(max(coords) - min(coords), dim, places=4)

    def test_oracle_preserves_orientation_and_multiplicity(self):
        a, b, c = (0, 0, 0), (1, 0, 0), (0, 1, 0)
        expected = fixtures.signature([(a, b, c)])
        self.assertEqual(expected, fixtures.signature([(b, c, a)]))
        self.assertNotEqual(expected, fixtures.signature([(b, a, c)]))
        self.assertNotEqual(expected, fixtures.signature([(a, b, c)] * 2))
        self.assertNotEqual(expected, fixtures.signature([(a, b, (0, 1, 0.0001))]))
        with self.assertRaises(ValueError):
            fixtures.decode(fixtures.encode([(a, b, c)])[:-1])

    def test_wrong_rejections_and_unproved_repairs_do_not_count(self):
        fake = {
            "status": "needs_review",
            "reason": "checks_failed",
            "before": {"failed_checks": ["holes"]},
            "after": None,
            "output_path": None,
            "export_verified": False,
        }
        self.assertFalse(run.score("off_spec", fake, None, True, False, "holes"))
        fake.update(status="failed", before={"failed_checks": ["dimensions"]})
        self.assertFalse(run.score("off_spec", fake, None, True, False, "holes"))
        fake.update(status="ready", output_path="copy", export_verified=True)
        self.assertFalse(run.score("repair", fake, False, True, True, "holes"))
        self.assertFalse(run.score("repair", fake, True, False, True, "holes"))
        self.assertFalse(run.score("repair", fake, True, True, False, "holes"))

    def test_archive_and_evidence_with_no_optional_dependency(self):
        with TemporaryDirectory(prefix="private-bench-") as tmp:
            root = Path(tmp) / "new"
            report = run.run(root, designs=fixtures.DESIGNS[:1])
            self.assertEqual(report["summary"]["unchanged"], 3)
            self.assertTrue(all(row["success"] for row in report["cases"]))
            self.assertIsNone(report["summary"]["trimesh_restored"])
            self.assertIn("CAD-Verify-Bench", (root / "index.html").read_text("utf-8"))
            with ZipFile(root / run.ARCHIVE) as z:
                self.assertIn("reviews/angle-cleat/repair/repaired.stl", z.namelist())
                self.assertEqual(
                    len([p for p in z.namelist() if p.endswith("report.html")]), 3
                )
                self.assertFalse(any(p.endswith("report.json") for p in z.namelist()))
                self.assertEqual(json.loads(z.read("results.json")), report)
                rows = list(csv.DictReader(io.StringIO(z.read("results.csv").decode())))
                self.assertEqual(len(rows), 3)
                for member in z.namelist():
                    if member.endswith((".json", ".html", ".csv")):
                        self.assertNotIn(b"private-bench-", z.read(member))
            for line in (root / "SHA256SUMS").read_text("ascii").splitlines():
                digest, name = line.split("  ")
                self.assertEqual(run.digest(root / name), digest)
            with self.assertRaises(FileExistsError):
                run.run(root, designs=fixtures.DESIGNS[:1])

    def test_no_credit_for_errors_even_when_no_mesh_is_delivered(self):
        with (
            TemporaryDirectory() as tmp,
            patch.object(run, "auto_repair", side_effect=RuntimeError("private")),
        ):
            report = run.run(Path(tmp) / "error", designs=fixtures.DESIGNS[:1])
            summary = report["summary"]
            self.assertEqual(summary["errors"], 3)
            self.assertEqual(summary["tasks"]["off_spec"], {"passed": 0, "total": 1})
            self.assertTrue(all(not c["success"] for c in report["cases"]))
