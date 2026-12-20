"""Exercise a freshly built desktop bundle without requiring a GUI."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

try:
    import tomllib
except ImportError:  # Python 3.10
    import tomli as tomllib

import agentic_mesh
from agentic_mesh.plate_demo import CONTRACT, plate, write_stl


ROOT = Path(__file__).resolve().parents[1]


class DesktopExtension:
    auto = False
    use_uv = os.getenv("MESH_REPAIR_TEST_UV") == "1"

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

    def build(self, name, *, revision=None):
        path = self.root / name / "extension.mcpb"
        args = [sys.executable, str(ROOT / "scripts/build_mcpb.py"), "--out", str(path)]
        if self.auto:
            args.append("--auto")
        if revision is not None:
            args.extend(["--revision", revision])
        subprocess.run(
            args,
            cwd=self.root,
            check=True,
            capture_output=True,
            timeout=15,
        )
        return path

    def launch(self, project, requests):
        server = self.manifest["server"]
        config = server["mcp_config"]
        env = dict(os.environ, HOME=str(self.root), USERPROFILE=str(self.root))
        for key, value in config["env"].items():
            env[key] = value.replace("${user_config.project_dir}", str(project))
        if self.use_uv:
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
            timeout=180 if self.use_uv else 90,
            input="".join(json.dumps({"jsonrpc": "2.0", **r}) + "\n" for r in requests),
        )

    def test_missing_project_fails_before_creating_a_workspace(self):
        result = self.launch("", [])
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("CAD export folder", result.stderr)
        self.assertFalse((self.root / ".mesh-repair-workspace").exists())

    def call(self, project, name, arguments):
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
                "params": {"name": name, "arguments": arguments},
            },
        ]
        run = self.launch(project, requests)
        self.assertEqual(run.returncode, 0, run.stderr)
        init, tools, check = [
            json.loads(line)["result"] for line in run.stdout.splitlines()
        ]
        self.assertEqual(init["serverInfo"]["name"], self.manifest["name"])
        self.assertEqual(init["serverInfo"]["version"], self.manifest["version"])
        names = [tool["name"] for tool in tools["tools"]]
        self.assertCountEqual(names, self.tools)
        self.assertCountEqual(names, [t["name"] for t in self.manifest["tools"]])
        self.assertFalse(check["isError"], check)
        return check["structuredContent"]

    def test_reproducible_bundle_with_pinned_server(self):
        self.assertEqual(self.bundle.read_bytes(), self.build("two").read_bytes())
        self.assertEqual(self.manifest["manifest_version"], "0.4")
        self.assertEqual(self.manifest["server"]["type"], "uv")
        self.assertTrue(self.manifest["user_config"]["project_dir"]["required"])
        version = agentic_mesh.__version__
        self.assertEqual(self.manifest["version"], version)
        self.assertNotIn("Preview", self.manifest["display_name"])
        project = tomllib.loads(
            (self.extension / "pyproject.toml").read_text(encoding="utf-8")
        )["project"]
        self.assertEqual(project["version"], version)
        self.assertEqual(project["dependencies"], [f"mesh-repair-mcp=={version}"])


class DesktopBundleTests(DesktopExtension, unittest.TestCase):
    tools = ["mesh_check", "mesh_fix", "mesh_compare", "mesh_deliver"]

    def test_unpack_and_check_an_offset_plate_in_the_selected_project(self):
        project = self.root / "My CAD files"
        project.mkdir()
        write_stl(project / "part.stl", plate(dx=0.5))
        write_stl(self.extension / "part.stl", plate())
        report = self.call(
            project, "mesh_check", {"input_path": "part.stl", "acceptance": CONTRACT}
        )
        self.assertEqual(report["input_path"], str(project / "part.stl"))
        self.assertEqual(report["status"], "failed")
        self.assertAlmostEqual(
            report["checks"]["holes"]["measured_spacing"], 40.5, places=4
        )
        store = self.root / ".mesh-repair-workspace" / "desktop"
        self.assertEqual(len(list(store.glob("*/workspace.sqlite3"))), 1)
        self.assertEqual(list(project.iterdir()), [project / "part.stl"])


class AutoDesktopBundleTests(DesktopExtension, unittest.TestCase):
    tools = ["mesh_check", "mesh_auto_repair"]
    auto = True

    def test_development_source_requires_explicit_revision(self):
        self.assertEqual(self.manifest["name"], "mesh-repair-auto")
        revision = "ab" * 20
        with ZipFile(self.build("dev", revision=revision)) as bundle:
            project = tomllib.loads(bundle.read("pyproject.toml").decode("utf-8"))[
                "project"
            ]
        self.assertEqual(
            project["dependencies"],
            [
                f"mesh-repair-mcp @ https://github.com/alphadl/mesh-repair-mcp/archive/{revision}.zip"
            ],
        )

    def test_rejects_unpinned_or_ambiguous_builds(self):
        out = self.root / "invalid.mcpb"
        for args in (
            ["--auto", "--revision", ""],
            ["--auto", "--revision", "main"],
            ["--auto", "--revision", "A" * 40],
            ["--auto", "--revision", "a" * 41],
            ["--revision", "ab" * 20],
        ):
            with self.subTest(args=args):
                run = subprocess.run(
                    [
                        sys.executable,
                        str(ROOT / "scripts/build_mcpb.py"),
                        "--out",
                        str(out),
                        *args,
                    ],
                    cwd=self.root,
                    capture_output=True,
                    text=True,
                    timeout=15,
                )
                self.assertNotEqual(run.returncode, 0)
                self.assertIn("--revision", run.stderr)
                self.assertFalse(out.exists())

    def test_inspection_and_project_isolation(self):
        project = self.root / "My CAD files"
        project.mkdir()
        source = project / "part.stl"
        write_stl(source, plate(dx=0.5))
        original = source.read_bytes()
        write_stl(self.extension / "part.stl", plate())
        report = self.call(
            project,
            "mesh_auto_repair",
            {
                "input_path": str(source),
                "acceptance": CONTRACT,
                "mode": "inspect",
                "language": "zh",
            },
        )
        self.assertEqual(report["status"], "failed")
        self.assertFalse(report["export_verified"])
        self.assertIsNone(report["output_path"])
        self.assertEqual(source.read_bytes(), original)
        html = Path(report["report_path"])
        data = Path(report["json_path"])
        self.assertEqual(html.parent, project / "part-review")
        self.assertTrue(html.is_file())
        self.assertEqual(data.parent, html.parent)
        self.assertEqual(json.loads(data.read_text(encoding="utf-8"))["language"], "zh")
        self.assertCountEqual(list(html.parent.iterdir()), [html, data])

        other = self.root / "Other project"
        other.mkdir()
        write_stl(other / "part.stl", plate(dx=0.5))
        check = self.call(
            other, "mesh_check", {"input_path": "part.stl", "acceptance": CONTRACT}
        )
        self.assertEqual(check["input_path"], str(other / "part.stl"))
        self.assertEqual(check["status"], "failed")
        store = self.root / ".mesh-repair-workspace"
        self.assertFalse((store / "desktop").exists())
        self.assertEqual(
            len(list((store / "desktop-auto").glob("*/workspace.sqlite3"))), 2
        )

    def test_repairs_into_a_fresh_project_directory(self):
        project = self.root / "My CAD files"
        project.mkdir()
        part = project / "part.stl"
        triangles = plate()
        write_stl(part, [*triangles, triangles[0]])
        original = part.read_bytes()
        write_stl(self.extension / "part.stl", triangles)
        report = self.call(
            project,
            "mesh_auto_repair",
            {
                "input_path": "part.stl",
                "output_dir": "review files",
                "acceptance": CONTRACT,
            },
        )
        self.assertEqual(report["status"], "ready")
        self.assertIs(report["export_verified"], True)
        self.assertEqual(part.read_bytes(), original)
        output = Path(report["output_path"])
        self.assertEqual(output.parent, project / "review files")
        self.assertTrue(output.is_file())
        self.assertFalse((self.extension / "review files").exists())
        self.assertEqual(report["before"]["topology"]["duplicate_faces"], 1)
        self.assertEqual(report["after"]["topology"]["duplicate_faces"], 0)
