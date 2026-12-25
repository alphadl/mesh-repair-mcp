import json
from pathlib import Path
import runpy
import unittest

ROOT = Path(__file__).resolve().parents[1]
notes = runpy.run_path(str(ROOT / "scripts/release_notes.py"))["notes"]


class ReleaseNotesTests(unittest.TestCase):
    def test_latest_only(self):
        source = "## Unreleased\n\n## 1.2.3 · 2026-12-26\n\n- New\n\n## 1.2.2 · 2026-12-25\n- Old"
        self.assertEqual(notes(source, "1.2.3"), "- New")
        for version, data in (("1.2.2", source), ("1.2.4", source),
                              ("1.2.3", source.replace("- New", "")),
                              ("1.2.3", source + "\n" + source)):
            with self.assertRaises(ValueError):
                notes(data, version)

    def test_project(self):
        version = json.loads((ROOT / "server.json").read_text(encoding="utf-8"))["version"]
        body = notes((ROOT / "CHANGELOG.md").read_text(encoding="utf-8"), version)
        self.assertTrue(body.startswith("- "))
