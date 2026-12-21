"""Check the installed viewer entry point and packaged viewer scripts."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
DESKTOP = ROOT / "examples/solidcraft/desktop"


class ViewerInstallation(unittest.TestCase):
    def test_launcher_and_snapshot(self):
        # Run in a separate process so the test also covers console script discovery.
        subprocess.run([sys.executable, "-I", str(DESKTOP / "test_viewer.py"), "-v"],
                       check=True, timeout=180)

    def test_version_and_permissions(self):
        version = json.loads((ROOT / "server.json").read_bytes())["version"]
        self.assertIn(f'VERSION = "{version}"', (DESKTOP / "install.py").read_text(encoding="utf-8"))
        self.assertIn(f'mesh-repair-mcp=={version}', (DESKTOP / "pyproject.toml").read_text())
        listing = json.loads((ROOT / "solidcraft-workshop.json").read_bytes())
        manifest = json.loads((DESKTOP.parent / "plugin/plugin.json").read_bytes())
        self.assertEqual(listing["version"], manifest["version"])
        self.assertEqual(listing["permissions"], ["files:read"])
        self.assertEqual(manifest["runtime"]["permissions"], {"files": [{"name": "reports", "read": True}]})
        package, = [ROOT / f["path"] for f in listing["files"] if f["role"] == "package"]
        self.assertTrue(package.is_file())
