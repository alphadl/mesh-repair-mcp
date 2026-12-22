"""Check the installed viewer entry point and packaged viewer scripts."""
from html import unescape
import json
from pathlib import Path
import re
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
DESKTOP = ROOT / "examples/solidcraft/desktop"


class ViewerInstallation(unittest.TestCase):
    def test_setup_uses_isolated_samples_and_links_both_reports(self):
        launcher = shutil.which("mesh-repair-view")
        self.assertIsNotNone(launcher)
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            installer = base / "install.py"
            shutil.copyfile(DESKTOP / "install.py", installer)
            first_run = runpy.run_path(str(installer))["first_run"]
            for case, source in (("source", "locally generated"), ("zip", "compact SolidCraft")):
                root = base / f"{case} & test"
                root.mkdir()
                start = first_run(root, sys.executable, launcher)
                page = start.read_text(encoding="utf-8")
                self.assertIn(source, page)
                snippet = re.search(r'<pre id="mcp">(.*?)</pre>', page, re.S)
                config = json.loads(unescape(snippet.group(1)))["mcpServers"]["mesh-repair"]
                self.assertTrue(Path(config["command"]).is_file())
                self.assertEqual(config["args"], [
                    "--cad", "--project-dir", str(root / "sample"),
                    "--workspace", str(root / "sample/.work"),
                ])
                self.assertIn(f"{case} &amp; test", page)
                self.assertIn("{file}", (root / "Send-to-App.txt").read_text(encoding="utf-8"))
                reports = re.findall(r'href="(sample/reports/[^"]+/report.html)"', page)
                self.assertEqual(len(reports), 2)
                for rel, status, spacing in zip(reports, ["failed", "ready"], [40.08, 40]):
                    report = root / rel
                    self.assertTrue(report.is_file())
                    result = json.loads(report.with_suffix(".json").read_bytes())
                    self.assertEqual(result["status"], status)
                    self.assertAlmostEqual(result["checks"]["holes"]["measured_spacing"], spacing, 4)
                snapshot = (root / "sample/reports/mesh-check.txt").read_bytes().splitlines()
                self.assertEqual(snapshot[:3], [b"MESH-CHECK/1", b"ready", b"nominal.stl"])
                if case == "source":
                    # Assemble a standalone setup folder without shipping binary test fixtures.
                    shutil.copytree(root / "sample", base / "sample", ignore=shutil.ignore_patterns("reports"))
            self.assertFalse((base / "sample/reports").exists())
            (base / "sample/offset.stl").unlink()
            broken = base / "partial"
            broken.mkdir()
            with self.assertRaisesRegex(SystemExit, "Missing offset.stl"):
                first_run(broken, sys.executable, launcher)
            self.assertFalse((broken / "Start-here.html").exists())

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
