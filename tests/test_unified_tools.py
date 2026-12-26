"""Exercise the old and new tool contracts through the unified server."""

import json
import re
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import numpy as np

from agentic_mesh.advanced import PUBLIC_NAMES
from agentic_mesh.interfaces import StdioSession, TOOLS, tool_catalog
from agentic_mesh.workspace import Workspace
from mesh_repair_advanced.agent_tools import list_agent_tools


class UnifiedServerTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.client = StdioSession(Workspace(self.root / "work"))
        self.initialized = self.request(
            "initialize",
            {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "test", "version": "1"},
            },
        )
        self.client.handle({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def request(self, method, params):
        return self.client.handle(
            {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
        )

    def call(self, name, **arguments):
        reply = self.request("tools/call", {"name": name, "arguments": arguments})
        self.assertNotIn("error", reply)
        value = reply["result"]
        self.assertFalse(value["isError"], value["structuredContent"])
        return value["structuredContent"]

    def test_full_startup_guide_only_names_available_tools(self):
        guide = self.initialized["result"]["instructions"]
        names = set(re.findall(r"\bmesh_\w+", guide))
        self.assertEqual(names, {"mesh_check", "mesh_auto_repair", "mesh_glb_audit"})
        self.assertLessEqual(names, {t["name"] for t in tool_catalog()})
        self.assertIn("read-only", guide)
        self.assertIn("export_verified=true", guide)

    def test_discovery_matches_both_implementations(self):
        for trusted in (False, True):
            actual = tool_catalog(trusted)
            advertised = {spec["name"]: spec for spec in actual}
            legacy = list_agent_tools(allow_code_execution=trusted)
            self.assertEqual(len(actual), len(advertised))
            self.assertEqual(len(actual), len(TOOLS) + len(legacy))
            self.assertEqual("mesh_build_from_code" in advertised, trusted)
            for original in legacy:
                name = PUBLIC_NAMES.get(original["name"], original["name"])
                self.assertEqual(
                    advertised[name]["inputSchema"], original["parameters"]
                )
                self.assertTrue(advertised[name]["_meta"]["agentic-mesh/family"])
        default = self.request("tools/list", {})["result"]["tools"]
        self.assertEqual(default, tool_catalog())
        default[-1]["inputSchema"]["properties"].clear()
        self.assertEqual(
            self.request("tools/list", {})["result"]["tools"], tool_catalog()
        )
        blocked = self.request(
            "tools/call", {"name": "mesh_build_from_code", "arguments": {"code": ""}}
        )
        self.assertEqual(blocked["error"]["code"], -32602)

    def test_documentation_covers_live_catalog(self):
        from mesh_repair_advanced.operations import OPERATIONS

        repo = Path(__file__).resolve().parents[1]
        advertised = {item["name"] for item in tool_catalog(True)}
        readme = (repo / "README.md").read_text(encoding="utf-8")
        examples = (repo / "docs/tool-examples.md").read_text(encoding="utf-8")
        self.assertIn("](docs/tool-examples.md)", readme)
        tool_cells = {}
        for row in examples.splitlines():
            if row.startswith("| `"):
                tool, before, after = (
                    cell.strip() for cell in row.strip("|").split("|")
                )
                self.assertTrue(before and after, tool)
                name = tool.split("`")[1]
                self.assertNotIn(name, tool_cells)
                tool_cells[name] = tool
        self.assertEqual(set(tool_cells), advertised)
        reference = (repo / "docs/tools.md").read_text(encoding="utf-8")
        links = re.findall(
            r"^\| \[`([a-z_]+)`\]\(tool-examples\.md#([^)]*)\)", reference, re.MULTILINE
        )
        self.assertCountEqual([name for name, anchor in links], advertised)
        for name, anchor in links:
            # GitHub prefixes an element's ID. A name alias also supports raw Markdown previews.
            source_id = "demo-" + name.replace("_", "-")
            self.assertEqual(anchor, "user-content-" + source_id)
            marker = f'<a id="{source_id}" name="{anchor}"></a>'
            self.assertIn(marker, tool_cells[name])
            # Keep old README bookmarks useful after the examples move.
            self.assertIn(f"{marker}[`{name}`](docs/tool-examples.md#{anchor})", readme)
        operations = (repo / "docs/advanced-operations.md").read_text(encoding="utf-8")
        for name in OPERATIONS:
            self.assertIn("`" + name + "`", operations)
        self.assertIn(f"**{len(tool_catalog())} tools**", readme)

    def test_cli_lists_each_enabled_tool_under_its_registered_family(self):
        for trusted in (False, True):
            command = [sys.executable, "-m", "agentic_mesh", "tools", "--list"]
            if trusted:
                command.append("--allow-code-execution")
            lines = subprocess.check_output(command, text=True, timeout=15).splitlines()
            listed = []
            family = None
            for line in lines:
                if line.startswith("  "):
                    listed.append((family, line.strip()))
                else:
                    family = line.lower()
            self.assertCountEqual(
                listed,
                [
                    (tool["_meta"]["agentic-mesh/family"], tool["name"])
                    for tool in tool_catalog(trusted)
                ],
            )

    def test_geometry_handoff_and_export_aliases(self):
        source = self.root / "source.npz"
        np.savez(
            source, vertices=[[0.0, 0, 0], [1.0, 0, 0], [0.0, 1, 0]], faces=[[0, 1, 2]]
        )
        simple = self.call("mesh_open", path=str(source))
        old_view = self.call("mesh_inspect", session_id=simple["session_id"])
        handoff = self.root / "handoff.npz"
        self.call(
            "mesh_export",
            session_id=simple["session_id"],
            expected_version=old_view["version"],
            accept_review=True,
            output=str(handoff),
        )
        self.call("mesh_file_inspect", input_path=str(handoff), backend="numpy")
        advanced = self.call(
            "mesh_session_open", input_path=str(handoff), backend="numpy"
        )
        sid = advanced["session_id"]
        before = self.call("mesh_session_inspect", session_id=sid)
        self.assertEqual(before["diagnostics"]["boundary_edges"], 3)
        branch = self.call("mesh_branch", session_id=sid)
        self.assertNotEqual(branch["session_id"], sid)
        checked = self.call(
            "mesh_verify", session_id=sid, options={"require_closed": True}
        )
        self.assertEqual(checked["verification"]["status"], "fail")
        exported = self.root / "advanced-review.npz"
        self.call(
            "mesh_session_export",
            session_id=sid,
            expected_version=before["version"],
            accept_needs_review=True,
            output_path=str(exported),
        )
        with np.load(exported, allow_pickle=False) as arrays:
            np.testing.assert_array_equal(arrays["faces"], [[0, 1, 2]])
        self.assertEqual(
            self.call("mesh_inspect", session_id=simple["session_id"])["digest"],
            simple["digest"],
        )

    def test_stl_export_reopens_with_the_same_solid_contract(self):
        source, target = self.root / "part.npz", self.root / "part.stl"
        # 1.1 rounds in binary STL, so the file and snapshot fingerprints differ.
        np.savez(
            source,
            vertices=[[0, 0, 0], [1.1, 0, 0], [0, 1, 0], [0, 0, 1]],
            faces=[[0, 2, 1], [0, 1, 3], [1, 2, 3], [0, 3, 2]],
        )

        def finalize(path):
            opened = self.call(
                "mesh_session_open",
                input_path=str(path),
                backend="numpy",
                profile="solid",
                acceptance={
                    "expected_dimensions": [1.1, 1, 1],
                    "dimension_tolerance": 1e-6,
                    "expected_components": 1,
                    "expected_genus": 0,
                },
            )
            return self.call("mesh_finalize", session_id=opened["session_id"])

        before = finalize(source)
        self.assertEqual(before["delivery"]["status"], "ready")
        exported = self.call(
            "mesh_session_export",
            session_id=before["session_id"],
            expected_version=before["version"],
            output_path=str(target),
        )
        self.assertEqual(exported["status"], "ready")
        self.assertEqual(exported["evidence_id"], before["evidence_id"])
        preview = self.call("mesh_open", path=str(target))["current"]
        after = finalize(target)
        self.assertEqual(after["delivery"]["status"], "ready")
        topology = after["verification"]["metrics"]["topology"]
        self.assertEqual(topology["genus"], 0)
        for key, metric, expected in (
            ("vertices", "num_vertices", 4),
            ("triangles", "num_faces", 4),
            ("components", "num_components", 1),
            ("boundary_edges", "boundary_edges", 0),
        ):
            self.assertEqual(preview[key], expected)
            self.assertEqual(topology[metric], expected)
        self.assertNotEqual(before["fingerprint"], after["fingerprint"])
        self.assertEqual(exported["readback"]["fingerprint"], after["fingerprint"])
        self.assertEqual(exported["readback"]["status"], "ready")

    def test_topology_contract_survives_exploratory_verification(self):
        source = self.root / "closed.npz"
        np.savez(
            source,
            vertices=[[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]],
            faces=[[0, 2, 1], [0, 1, 3], [1, 2, 3], [0, 3, 2]],
        )
        opened = self.call(
            "mesh_session_open",
            input_path=str(source),
            backend="numpy",
            profile="solid",
            acceptance={"expected_euler_characteristic": 0, "expected_genus": 1},
        )
        sid = opened["session_id"]
        inspected = self.call(
            "mesh_verify",
            session_id=sid,
            options={"expected_euler_characteristic": 2, "expected_genus": 0},
        )
        self.assertEqual(inspected["verification"]["status"], "pass")
        finalized = self.call("mesh_finalize", session_id=sid, expected_version=0)
        self.assertEqual(finalized["delivery"]["status"], "failed")
        for name in ("euler_characteristic", "genus"):
            self.assertEqual(
                finalized["verification"]["checks"][name]["status"], "fail"
            )
        dest = self.root / "blocked.npz"
        reply = self.request(
            "tools/call",
            {
                "name": "mesh_session_export",
                "arguments": {
                    "session_id": sid,
                    "output_path": str(dest),
                    "expected_version": 0,
                    "accept_needs_review": True,
                },
            },
        )
        self.assertTrue(reply["result"]["isError"])
        self.assertFalse(dest.exists())

    def test_advanced_cli_preserves_wire_names_and_configuration(self):
        def cli(*args):
            return json.loads(
                subprocess.check_output(
                    [sys.executable, "-m", "agentic_mesh", *args], text=True, timeout=15
                )
            )

        original = cli("advanced", "agent-tools")
        self.assertEqual(original, list_agent_tools())
        self.assertEqual(cli("tools", "--allow-code-execution"), tool_catalog(True))
        config = cli(
            "mcp-config",
            "--workspace",
            str(self.root),
            "--allow-code-execution",
            "--timeout",
            "12",
            "--live-directory",
            str(self.root / "live"),
        )
        args = config["mcpServers"]["mesh-repair-mcp"]["args"]
        self.assertIn("--allow-code-execution", args)
        self.assertEqual(args[args.index("--timeout") + 1], "12.0")
        self.assertEqual(
            args[args.index("--live-directory") + 1],
            str((self.root / "live").resolve()),
        )
