"""Protect both legacy stdio and compact onboarding."""

import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from agentic_mesh.interfaces import StdioSession, main, tool_catalog
from agentic_mesh.workspace import Workspace


class CoreTests(unittest.TestCase):
    def config(self, *args, ok=True):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            status = main(["mcp-config", *args])
        self.assertEqual(status, 0 if ok else 1, err.getvalue())
        if not ok:
            return err.getvalue()
        return json.loads(out.getvalue())["mcpServers"]["mesh-repair-mcp"]["args"]

    def test_fresh_configs_and_old_sessions(self):
        with tempfile.TemporaryDirectory() as folder:
            workspace = Path(folder) / "no-writes"
            fresh = self.config("--launcher", "python")
            self.assertIn("--auto", fresh)
            self.assertEqual(fresh[0], "-I")
            self.assertIn("--core", self.config("--core", "--launcher", "python"))
            for args in [
                self.config("--full"),
                self.config("--workspace", str(workspace)),
            ]:
                self.assertFalse(
                    {"--auto", "--cad", "--core", "--allow-code-execution"} & set(args)
                )
            self.assertFalse(workspace.exists())
            self.assertEqual(len(tool_catalog()), 47)
            self.assertEqual(len(tool_catalog(True)), 48)
            with patch("shutil.which", return_value="/usr/bin/uvx"):
                self.assertIn("--auto", self.config("--launcher", "uvx"))
                if "mesh-repair-mcp@0.6.0" in self.config("--launcher", "uvx"):
                    self.assertIn(
                        "0.6.0", self.config("--core", "--launcher", "uvx", ok=False)
                    )

    def test_union_and_annotations(self):
        core = {t["name"]: t for t in tool_catalog(True, core=True)}
        cad = {t["name"]: t for t in tool_catalog(cad=True)}
        auto = {t["name"]: t for t in tool_catalog(auto=True)}
        self.assertEqual(set(core), set(auto) | set(cad))
        self.assertEqual(len(core), 5)
        self.assertNotIn("mesh_auto_repair", cad["mesh_fix"]["description"])
        self.assertIn("mesh_auto_repair", core["mesh_fix"]["description"])
        self.assertTrue(core["mesh_check"]["annotations"]["readOnlyHint"])
        for name in set(core) - {"mesh_check"}:
            flags = core[name]["annotations"]
            self.assertFalse(flags["readOnlyHint"])
            self.assertFalse(flags["destructiveHint"])
            self.assertFalse(flags["idempotentHint"])
        with self.assertRaises(ValueError):
            tool_catalog(core=True, auto=True)

    def test_dispatch_rejects_hidden_tools(self):
        with tempfile.TemporaryDirectory() as root:
            server = StdioSession(
                Workspace(Path(root)), core=True, allow_code_execution=True
            )

            def message(method, params, request=True):
                obj = {"jsonrpc": "2.0", "method": method, "params": params}
                if request:
                    obj["id"] = 1
                return server.handle(obj)

            message(
                "initialize",
                {
                    "protocolVersion": "2025-06-18",
                    "capabilities": {},
                    "clientInfo": {"name": "test", "version": "1"},
                },
            )
            message("notifications/initialized", {}, False)
            self.assertEqual(
                message("tools/list", {})["result"]["tools"], tool_catalog(core=True)
            )
            for name in ("mesh_open", "mesh_session_open", "mesh_build_from_code"):
                self.assertEqual(
                    message("tools/call", {"name": name, "arguments": {}})["error"][
                        "code"
                    ],
                    -32602,
                )
