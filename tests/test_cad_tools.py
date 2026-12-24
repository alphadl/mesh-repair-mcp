"""Read-only checks, constrained delivery and the small MCP catalog."""

from contextlib import redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

import agentic_mesh
from agentic_mesh.interfaces import StdioSession, main, tool_catalog
from agentic_mesh.workspace import Workspace
from mesh_repair_advanced.agent_tools import dispatch_agent_tool
from mesh_repair_advanced.cad import mesh_check
from mesh_repair_advanced.io import load_mesh


class CadToolsTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.input = self.root / "part.npz"
        self.workspace = self.root / "work"
        self.faces = [[0, 2, 1], [0, 1, 3], [0, 3, 2], [1, 2, 3]]
        self.write(self.faces)

    def write(self, faces, **extra):
        np.savez(
            self.input,
            vertices=[[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]],
            faces=faces,
            **extra,
        )

    def cli(self, *args):
        with redirect_stdout(StringIO()) as stream:
            code = main([str(arg) for arg in args])
        return code, stream.getvalue()

    def server(self, cad=True, project_dir=None):
        server = StdioSession(
            Workspace(self.workspace),
            cad=cad,
            project_dir=project_dir,
            allow_code_execution=True,
        )
        server.handle(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-06-18",
                    "capabilities": {},
                    "clientInfo": {"name": "CAD", "version": "1"},
                },
            }
        )
        server.handle({"jsonrpc": "2.0", "method": "notifications/initialized"})
        return server

    def rpc(self, server, name, **arguments):
        response = server.handle(
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {"name": name, "arguments": arguments},
            }
        )
        return response

    def tool(self, name, **arguments):
        return dispatch_agent_tool(
            {"name": name, "arguments": arguments}, workspace_root=self.workspace
        )

    def test_check_is_read_only_and_shared_by_cli_and_mcp(self):
        original = self.input.read_bytes()
        contract = {
            "expected_components": 1,
            "expected_dimensions": [1, 1, 1],
            "expected_genus": 0,
        }
        path = self.root / "contract.json"
        path.write_text(json.dumps(contract))
        code, stdout = self.cli("check", self.input, "--contract", path, "--json")
        report = json.loads(stdout)
        self.assertEqual((code, report["status"]), (0, "ready"))
        self.assertEqual(report["topology"]["genus"], 0)
        self.assertNotIn("session_id", report)
        self.assertEqual(
            self.tool("mesh_check", input_path=str(self.input), acceptance=contract)[
                "result"
            ],
            report,
        )
        self.assertFalse(self.workspace.exists())
        self.assertEqual(set(self.root.iterdir()), {self.input, path})
        server = self.server()
        catalog = server.handle({"jsonrpc": "2.0", "id": 3, "method": "tools/list"})[
            "result"
        ]["tools"]
        self.assertEqual(catalog, tool_catalog(cad=True))
        for tools in (catalog, tool_catalog()):
            check = next(tool for tool in tools if tool["name"] == "mesh_check")
            self.assertEqual(
                check["annotations"], {"readOnlyHint": True, "idempotentHint": True}
            )
        self.assertEqual(
            {tool["name"] for tool in catalog},
            {"mesh_check", "mesh_fix", "mesh_compare", "mesh_deliver"},
        )
        for hidden in (
            "mesh_session_open",
            "mesh_open",
            "mesh_apply",
            "mesh_build_from_code",
        ):
            self.assertEqual(self.rpc(server, hidden)["error"]["code"], -32602)
        reply = self.rpc(
            server, "mesh_check", input_path=str(self.input), acceptance=contract
        )["result"]
        self.assertFalse(reply["isError"])
        self.assertEqual(reply["structuredContent"], report)
        self.assertEqual(self.input.read_bytes(), original)
        self.assertFalse((self.workspace / "advanced").exists())

    def test_exit_codes_distinguish_fail_review_error_and_invalid_contracts(self):
        path = self.root / "contract.json"
        for payload, code, status in [
            ('{"expected_dimensions":[1,1,2]}', 1, "failed"),
            ('{"max_tests":1}', 3, "needs_review"),
            ('{"expected_components":0}', 2, "error"),
            ('{"unknown":1}', 2, "error"),
            ('{"expected_components":2,"expected_components":1}', 2, "error"),
            ('{"dimension_tolerance":NaN}', 2, "error"),
            ("null", 2, "error"),
            ("{", 2, "error"),
        ]:
            with self.subTest(contract=payload):
                path.write_text(payload)
                actual, stdout = self.cli(
                    "check", self.input, "--contract", path, "--json"
                )
                self.assertEqual((actual, json.loads(stdout)["status"]), (code, status))
        self.write(self.faces[:-1])
        self.assertEqual(self.cli("check", self.input, "--json")[0], 1)
        self.assertEqual(
            self.cli("check", self.input, "--profile", "surface", "--json")[0], 0
        )
        self.assertEqual(self.cli("check", self.root / "missing.stl", "--json")[0], 2)

    def test_check_rejects_malformed_npz_blender_metadata_as_json(self):
        for source in (
            0,
            None,
            [],
            {"materials": None},
            {"materials": "gold"},
            {"materials": [0]},
        ):
            with self.subTest(source=source):
                self.write(
                    self.faces, metadata_json=json.dumps({"blender_source": source})
                )
                code, stdout = self.cli("check", self.input, "--json")
                report = json.loads(stdout)
                self.assertEqual((code, report["status"]), (2, "error"))
                self.assertIn("blender_source", report["error"])

        source = {"materials": [None, "gold"], "uv_layers": ["UVMap"]}
        self.write(self.faces, metadata_json=json.dumps({"blender_source": source}))
        code, stdout = self.cli("check", self.input, "--json")
        self.assertEqual((code, json.loads(stdout)["status"]), (0, "ready"))
        self.assertEqual(load_mesh(self.input).metadata["blender_source"], source)

    def test_missing_reference_never_uses_input_as_its_own_reference(self):
        report = mesh_check(self.input, acceptance={"max_surface_distance": 0.1})
        self.assertEqual(report["status"], "needs_review")
        self.assertIn("reference_constraints", report["unknown_checks"])
        reference = self.root / "offset.npz"
        original = load_mesh(self.input)
        np.savez(
            reference, vertices=original.vertices + [5, 0, 0], faces=original.faces
        )
        report = mesh_check(
            self.input,
            reference_path=reference,
            acceptance={"max_surface_distance": 0.1},
        )
        self.assertEqual(report["status"], "failed")
        self.assertIn("surface_distance", report["failed_checks"])

    def test_repair_branch_comparison_and_version_bound_delivery(self):
        self.write([self.faces[0][::-1], *self.faces[1:]])
        source = self.input.read_bytes()
        self.assertEqual(mesh_check(self.input)["status"], "failed")
        fixed = self.tool(
            "mesh_fix", input_path=str(self.input), acceptance={"expected_genus": 0}
        )["result"]
        self.assertEqual(fixed["status"], "ready")
        comparison = self.tool("mesh_compare", session_ids=fixed["session_ids"])[
            "result"
        ]
        by_id = {c["session_id"]: c for c in comparison["candidates"]}
        self.assertEqual(by_id[fixed["session_id"]]["delivery_status"], "ready")
        self.assertEqual(
            by_id[fixed["original_session_id"]]["delivery_status"], "failed"
        )
        output = self.root / "out.stl"
        args = {
            "session_id": fixed["session_id"],
            "output_path": str(output),
            "expected_version": fixed["version"],
        }
        for invalid in (
            {"expected_version": 0},
            {"session_id": fixed["original_session_id"], "expected_version": 0},
            {"overwrite": True},
            {"output_path": str(self.input)},
            {"output_path": str(output.with_suffix(".obj"))},
        ):
            self.assertFalse(self.tool("mesh_deliver", **(args | invalid))["ok"])
            self.assertFalse(output.exists())
        receipt = self.tool("mesh_deliver", **args)["result"]
        self.assertEqual(receipt["evidence_id"], fixed["evidence_id"])
        self.assertEqual(
            receipt["readback"]["fingerprint"], mesh_check(output)["fingerprint"]
        )
        data = output.read_bytes()
        self.assertFalse(self.tool("mesh_deliver", **args)["ok"])
        self.assertEqual(output.read_bytes(), data)
        self.assertEqual(self.input.read_bytes(), source)

    def test_delivery_never_waives_failed_or_incomplete_checks(self):
        for contract, status in [
            ({"expected_components": 2}, "failed"),
            ({"max_tests": 1}, "needs_review"),
        ]:
            fixed = self.tool(
                "mesh_fix", input_path=str(self.input), acceptance=contract
            )["result"]
            self.assertEqual(fixed["status"], status)
            dest = self.root / "forbidden.stl"
            args = {
                "session_id": fixed["session_id"],
                "expected_version": fixed["version"],
                "output_path": str(dest),
            }
            self.assertFalse(self.tool("mesh_deliver", **args)["ok"])
            self.assertFalse(
                self.tool("mesh_deliver", **args, accept_needs_review=True)["ok"]
            )
            self.assertFalse(dest.exists())

    def test_wrong_session_type_suggests_correct_next_tool(self):
        server = self.server(cad=False)
        preview = self.rpc(server, "mesh_open", path=str(self.input))["result"][
            "structuredContent"
        ]
        wrong = self.rpc(server, "mesh_verify", session_id=preview["session_id"])[
            "result"
        ]
        self.assertTrue(wrong["isError"])
        self.assertIn("mesh_inspect", wrong["structuredContent"]["error"]["next_step"])
        self.assertEqual(
            json.loads(wrong["content"][0]["text"]), wrong["structuredContent"]
        )
        fixed = self.tool("mesh_fix", input_path=str(self.input))["result"]
        wrong = self.rpc(server, "mesh_inspect", session_id=fixed["session_id"])[
            "result"
        ]
        self.assertTrue(wrong["isError"])
        self.assertIn("mesh_session_inspect", wrong["structuredContent"]["next_step"])

    def test_client_configs_reproduce_restricted_catalog(self):
        path = self.root / "工作 space"
        for client, key in (
            ("generic", "mcpServers"),
            ("cursor", "mcpServers"),
            ("claude", "mcpServers"),
            ("vscode", "servers"),
        ):
            code, stdout = self.cli(
                "mcp-config", "--cad", "--client", client, "--workspace", path
            )
            self.assertEqual(code, 0)
            cfg = json.loads(stdout)[key]["mesh-repair-mcp"]
            self.assertIn("--cad", cfg["args"])
            self.assertEqual(
                cfg["args"][cfg["args"].index("--project-dir") + 1], str(Path.cwd())
            )
            self.assertIn(str(path.resolve()), cfg["args"])
            if client == "vscode":
                self.assertEqual(cfg["type"], "stdio")
        code, stdout = self.cli(
            "mcp-config",
            "--cad",
            "--client",
            "codex",
            "--workspace",
            path,
            "--blender",
            sys.executable,
        )
        self.assertEqual(code, 0)
        self.assertIn("[mcp_servers.mesh-repair-mcp]", stdout)
        if sys.version_info >= (3, 11):
            import tomllib

            entry = tomllib.loads(stdout)["mcp_servers"]["mesh-repair-mcp"]
            self.assertIn("--cad", entry["args"])
            self.assertIn(str(path.resolve()), entry["args"])
            self.assertEqual(
                entry["env"]["AGENTIC_MESH_BLENDER"],
                str(Path(sys.executable).resolve()),
            )
        self.assertFalse(path.exists())
        reply = subprocess.run(
            [sys.executable, "-m", "agentic_mesh", "tools", "--cad"],
            text=True,
            capture_output=True,
            timeout=20,
            check=True,
        )
        self.assertEqual(json.loads(reply.stdout), tool_catalog(cad=True))

    def test_pinned_uvx_launcher_and_stable_python_override(self):
        uvx = str(self.root / "bin" / "uvx")

        def generated(launcher):
            code, text = self.cli("mcp-config", "--cad", "--launcher", launcher)
            self.assertEqual(code, 0)
            return json.loads(text)["mcpServers"]["mesh-repair-mcp"]

        with patch.dict(os.environ, UV="uv"), patch("shutil.which", return_value=uvx):
            with patch.object(sys, "prefix", str(self.root / ".venv")):
                self.assertEqual(generated("auto")["command"], sys.executable)
                explicit = generated("uvx")
            with patch.object(
                sys, "prefix", str(self.root / "archive-v0" / "temporary")
            ):
                self.assertEqual(generated("auto"), explicit)
                self.assertEqual(generated("python")["command"], sys.executable)
        self.assertEqual(explicit["command"], uvx)
        self.assertEqual(
            explicit["args"][0], f"mesh-repair-mcp@{agentic_mesh.__version__}"
        )
        self.assertIn("--cad", explicit["args"])

    def test_generated_cad_server_never_checks_a_same_named_file_in_client_directory(
        self,
    ):
        # The intended part is open. The client happens to have a closed one.
        client = self.root / "elsewhere"
        client.mkdir()
        (client / self.input.name).write_bytes(self.input.read_bytes())
        self.write(self.faces[:-1])
        code, text = self.cli(
            "mcp-config",
            "--cad",
            "--launcher",
            "python",
            "--workspace",
            self.workspace,
            "--project-dir",
            self.root,
        )
        self.assertEqual(code, 0)
        cfg = json.loads(text)["mcpServers"]["mesh-repair-mcp"]
        requests = [
            {
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-06-18",
                    "capabilities": {},
                    "clientInfo": {"name": "CAD", "version": "1"},
                },
            },
            {"method": "notifications/initialized"},
            {
                "id": 2,
                "method": "tools/call",
                "params": {
                    "name": "mesh_check",
                    "arguments": {"input_path": self.input.name},
                },
            },
        ]
        result = subprocess.run(
            [cfg["command"], *cfg["args"]],
            cwd=client,
            input="".join(json.dumps({"jsonrpc": "2.0", **r}) + "\n" for r in requests),
            text=True,
            capture_output=True,
            timeout=25,
            check=True,
            env={
                **os.environ,
                "PYTHONPATH": str(Path(agentic_mesh.__file__).resolve().parents[1]),
            },
        )
        report = json.loads(result.stdout.splitlines()[-1])["result"][
            "structuredContent"
        ]
        self.assertEqual(report["input_path"], str(self.input.resolve()))
        self.assertEqual(report["status"], "failed")

    def test_unbound_cad_client_never_guesses_relative_asset_paths(self):
        server = self.server()
        for name, key in (
            ("mesh_check", "input_path"),
            ("mesh_fix", "input_path"),
            ("mesh_check", "reference_path"),
            ("mesh_deliver", "output_path"),
        ):
            with self.subTest(tool=name, path=key):
                with patch.object(server.advanced, "call") as dispatch:
                    failure = self.rpc(server, name, **{key: "part.stl"})["result"]
                    dispatch.assert_not_called()
                self.assertTrue(failure["isError"])
                self.assertIn("absolute " + key, json.dumps(failure))
        url = self.rpc(server, "mesh_check", input_path=self.input.as_uri())["result"]
        self.assertTrue(url["isError"])
        self.assertIn("local filesystem path", json.dumps(url))
        self.assertEqual(
            self.rpc(server, "mesh_check", input_path=str(self.input))["result"][
                "structuredContent"
            ]["status"],
            "ready",
        )

    def test_cad_reference_and_delivery_paths_share_the_project_directory(self):
        server = self.server(project_dir=self.root.resolve())
        reference = self.root / "shifted.npz"
        mesh = load_mesh(self.input)
        np.savez(reference, vertices=mesh.vertices + [5, 0, 0], faces=mesh.faces)
        checked = self.rpc(
            server,
            "mesh_check",
            input_path=str(self.input),
            reference_path=reference.name,
            acceptance={"max_surface_distance": 0.01},
        )["result"]["structuredContent"]
        self.assertIn("surface_distance", checked["failed_checks"])
        fixed = self.rpc(server, "mesh_fix", input_path=self.input.name)["result"][
            "structuredContent"
        ]
        result = self.rpc(
            server,
            "mesh_deliver",
            session_id=fixed["session_id"],
            expected_version=fixed["version"],
            output_path="export.stl",
        )["result"]["structuredContent"]
        self.assertEqual(result["output_path"], str(self.root.resolve() / "export.stl"))
        self.assertEqual(result["status"], "ready")
