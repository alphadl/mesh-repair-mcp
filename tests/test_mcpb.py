"""Exercise a freshly built desktop bundle without requiring a GUI."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

import agentic_mesh
from agentic_mesh.plate_demo import CONTRACT, plate, write_stl


ROOT = Path(__file__).resolve().parents[1]


class DesktopBundleTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.extension = self.root / "Desktop extension"
        self.bundle = self.build("one")
        with ZipFile(self.bundle) as archive:
            self.assertCountEqual(
                archive.namelist(),
                ["manifest.json", "pyproject.toml", "server.py", "LICENSE"],
            )
            self.manifest = json.loads(archive.read("manifest.json"))
            archive.extractall(self.extension)

    def build(self, name):
        path = self.root / name / "mesh-repair-mcp.mcpb"
        subprocess.run(
            [sys.executable, str(ROOT / "scripts/build_mcpb.py"), "--out", str(path)],
            cwd=self.root,
            check=True,
            capture_output=True,
            timeout=15,
        )
        return path

    def test_reproducible_bundle_with_pinned_server(self):
        self.assertEqual(self.bundle.read_bytes(), self.build("two").read_bytes())
        self.assertEqual(self.manifest["manifest_version"], "0.4")
        self.assertEqual(self.manifest["server"]["type"], "uv")
        self.assertTrue(self.manifest["user_config"]["project_dir"]["required"])
        version = self.manifest["version"]
        self.assertIn(
            f'"mesh-repair-mcp=={version}"',
            (self.extension / "pyproject.toml").read_text(encoding="utf-8"),
        )

    def launch(self, project, requests):
        server = self.manifest["server"]
        config = server["mcp_config"]
        env = dict(os.environ, HOME=str(self.root), USERPROFILE=str(self.root))
        for key, value in config["env"].items():
            env[key] = value.replace("${user_config.project_dir}", str(project))
        if os.getenv("MESH_REPAIR_TEST_UV") == "1":
            env.pop("PYTHONPATH", None)
            args = [
                arg.replace("${__dirname}", str(self.extension))
                for arg in config["args"]
            ]
            command = [config["command"], *args]
        else:
            # Use the installed wheel or local source tree for ordinary offline tests.
            env["PYTHONPATH"] = str(Path(agentic_mesh.__file__).resolve().parents[1])
            command = [sys.executable, str(self.extension / server["entry_point"])]
        return subprocess.run(
            command,
            cwd=self.root,
            env=env,
            capture_output=True,
            text=True,
            timeout=90,
            input="".join(json.dumps({"jsonrpc": "2.0", **r}) + "\n" for r in requests),
        )

    def test_missing_project_fails_before_creating_a_workspace(self):
        result = self.launch("", [])
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("CAD export folder", result.stderr)
        self.assertFalse((self.root / ".mesh-repair-workspace").exists())

    def test_unpack_and_check_an_offset_plate_in_the_selected_project(self):
        project = self.root / "My CAD files"
        project.mkdir()
        write_stl(project / "part.stl", plate(dx=0.5))
        write_stl(self.extension / "part.stl", plate())
        requests = [
            {
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-06-18",
                    "capabilities": {},
                    "clientInfo": {"name": "desktop-test", "version": "1"},
                },
            },
            {"method": "notifications/initialized"},
            {"id": 2, "method": "tools/list"},
            {
                "id": 3,
                "method": "tools/call",
                "params": {
                    "name": "mesh_check",
                    "arguments": {"input_path": "part.stl", "acceptance": CONTRACT},
                },
            },
        ]
        run = self.launch(project, requests)
        self.assertEqual(run.returncode, 0, run.stderr)
        init, tools, check = [
            json.loads(line)["result"] for line in run.stdout.splitlines()
        ]
        self.assertEqual(init["serverInfo"]["name"], self.manifest["name"])
        if os.getenv("MESH_REPAIR_TEST_UV") == "1":
            self.assertEqual(init["serverInfo"]["version"], self.manifest["version"])
        names = [tool["name"] for tool in tools["tools"]]
        self.assertCountEqual(
            names, ["mesh_check", "mesh_fix", "mesh_compare", "mesh_deliver"]
        )
        self.assertCountEqual(names, [t["name"] for t in self.manifest["tools"]])
        self.assertFalse(check["isError"])
        report = check["structuredContent"]
        self.assertEqual(report["input_path"], str(project / "part.stl"))
        self.assertEqual(report["status"], "failed")
        self.assertAlmostEqual(
            report["checks"]["holes"]["measured_spacing"], 40.5, places=4
        )
        store = self.root / ".mesh-repair-workspace" / "desktop"
        self.assertEqual(len(list(store.glob("*/workspace.sqlite3"))), 1)
        self.assertEqual(list(project.iterdir()), [project / "part.stl"])
