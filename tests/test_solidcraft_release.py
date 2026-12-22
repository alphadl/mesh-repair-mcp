"""Check the SolidCraft release asset without installing a host."""

import json
from pathlib import Path
import shutil
import tempfile
import unittest
from zipfile import ZipFile

from scripts.stage_solidcraft_plugin import ROOT, stage


class SolidCraftReleaseTest(unittest.TestCase):
    def test_release_matches_workshop(self):
        listing = json.loads((ROOT / "solidcraft-workshop.json").read_bytes())
        package, = [f["path"] for f in listing["files"] if f["role"] == "package"]
        with tempfile.TemporaryDirectory() as tmp:
            result = stage(ROOT, Path(tmp))
            self.assertEqual(result.name, "mesh-check-viewer.zip")
            self.assertEqual(result.read_bytes(), (ROOT / package).read_bytes())

    def test_wrong_package_fails_before_writing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = Path("examples/solidcraft/plugin")
            (root / path).mkdir(parents=True)
            shutil.copy(ROOT / "solidcraft-workshop.json", root)
            shutil.copy(ROOT / path / "plugin.json", root / path)
            manifest = json.loads((root / path / "plugin.json").read_bytes())
            with ZipFile(root / path / f"mesh-check-viewer-{manifest['version']}.zip", "w") as z:
                z.writestr("plate.json", "{}")
            with self.assertRaisesRegex(ValueError, "archive contents"):
                stage(root, root)
            self.assertFalse((root / "mesh-check-viewer.zip").exists())
