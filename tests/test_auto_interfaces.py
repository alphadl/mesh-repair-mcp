"""Exercise the same job through public interfaces and the isolated MCP worker."""

import json
import os
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from agentic_mesh.interfaces import StdioSession, main, tool_catalog
from agentic_mesh.plate_demo import CONTRACT, plate, write_stl
from agentic_mesh.workspace import Workspace


class AutoInterfaces(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.part = self.root / "支架 v2.obj"
        self.part.write_bytes(
            (
                Path(__file__).resolve().parents[1]
                / "examples/meshes/inverted-tetrahedron.obj"
            ).read_bytes()
        )

    def cli(self, *args):
        with redirect_stdout(StringIO()) as out:
            code = main([str(a) for a in args])
        return code, out.getvalue()

    def test_auto_cli_reports_drawing_error_and_preserves_original(self):
        source = self.root / "bad.stl"
        write_stl(source, plate(dx=0.5))
        contract = self.root / "drawing.json"
        contract.write_text(json.dumps(CONTRACT))
        code, output = self.cli("auto", source, "--lang", "zh", "--contract", contract)
        self.assertEqual(code, 1)
        self.assertIn("40.5", output)
        self.assertIn("+0.5", output)
        self.assertIn("40 ± 0.05", output)
        self.assertIn("未通过，超出公差 0.45", output)
        self.assertIn("未输出", output)
        self.assertFalse((self.root / "bad-review/repaired.stl").exists())
        code, output = self.cli("auto", source, "--json", "--inspect-only")
        result = json.loads(output)
        self.assertEqual((code, result["scope"]), (0, "geometry_only"))
        self.assertIsNone(result["output_path"])
        self.assertTrue(Path(result["report_path"]).exists())
        contract.write_text('{"expected_genus":0,"expected_genus":2}')
        code, output = self.cli("auto", source, "--json", "--contract", contract)
        self.assertEqual((code, json.loads(output)["status"]), (2, "error"))

    @patch.dict(os.environ, PYTHONIOENCODING="cp1252")
    def test_project_bound_auto_server_has_only_two_tools(self):
        session = StdioSession(
            Workspace(self.root / "work"), auto=True, project_dir=self.root
        )

        def request(method, **params):
            return session.handle(
                {"method": method, "params": params, "jsonrpc": "2.0", "id": 1}
            )

        request(
            "initialize",
            protocolVersion="2025-06-18",
            capabilities={},
            clientInfo={"name": "example", "version": "1"},
        )
        session.handle({"method": "notifications/initialized", "jsonrpc": "2.0"})
        tools = request("tools/list")["result"]["tools"]
        self.assertEqual(tools, tool_catalog(auto=True))
        self.assertEqual(
            {item["name"] for item in tools}, {"mesh_check", "mesh_auto_repair"}
        )
        self.assertEqual(
            request("tools/call", name="mesh_fix", arguments={})["error"]["code"],
            -32602,
        )
        args = {"input_path": self.part.name}
        check = request("tools/call", name="mesh_check", arguments=args)["result"]
        self.assertFalse(check["isError"], check)
        self.assertEqual(check["structuredContent"]["scope"], "geometry_only")
        before = self.part.read_bytes()
        response = request(
            "tools/call",
            name="mesh_auto_repair",
            arguments={**args, "output_dir": "review", "language": "zh"},
        )["result"]
        self.assertFalse(response["isError"], response)
        data = response["structuredContent"]
        self.assertEqual(
            data,
            json.loads((self.root / "review/report.json").read_text(encoding="utf-8")),
        )
        self.assertTrue(data["export_verified"])
        self.assertEqual(self.part.read_bytes(), before)
        self.assertTrue(Path(data["output_path"]).is_file())
        for path in [
            "https://example.com/out",
            str(self.root / "work/advanced/sessions/invalid"),
        ]:
            blocked = request(
                "tools/call",
                name="mesh_auto_repair",
                arguments={**args, "output_dir": path},
            )["result"]
            self.assertTrue(blocked["isError"])

    def test_auto_launcher_pins_source_and_checks_paths(self):
        commit = "abc1" * 10
        with patch("shutil.which", return_value=str(self.root / "uvx")):
            code, text = self.cli(
                "setup",
                "codex",
                "--project-dir",
                self.root,
                "--source-revision",
                commit,
                "--dry-run",
            )
        args = json.loads(text)["entry"]["args"]
        self.assertEqual(code, 0)
        self.assertIn(
            "https://github.com/alphadl/mesh-repair-mcp/archive/" + commit + ".zip",
            args,
        )
        self.assertIn("--auto", args)
        self.assertEqual(args[args.index("--project-dir") + 1], str(self.root))
        self.assertFalse((self.root / ".codex").exists())
        code, text = self.cli(
            "mcp-config", "--auto", "--project-dir", self.root, "--launcher", "python"
        )
        self.assertEqual(code, 0)
        self.assertIn(
            "--auto", json.loads(text)["mcpServers"]["mesh-repair-mcp"]["args"]
        )
        self.assertEqual(os.listdir(self.root), [self.part.name])
