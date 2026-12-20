"""The Codex and Claude Code marketplace resolves to one portable CAD plugin."""

import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import agentic_mesh
from agentic_mesh.probe import probe

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins" / "mesh-repair-mcp"


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


class ClientPluginTests(unittest.TestCase):
    def test_marketplace_resolves_one_self_contained_plugin(self):
        market = read_json(ROOT / ".claude-plugin/marketplace.json")
        self.assertEqual(market["name"], "alphadl-cad")
        (entry,) = market["plugins"]
        self.assertEqual(entry["source"], "./plugins/mesh-repair-mcp")
        manifest = read_json(PLUGIN / ".claude-plugin/plugin.json")
        self.assertEqual(entry["name"], manifest["name"])
        self.assertEqual(manifest["name"], PLUGIN.name)
        self.assertRegex(manifest["version"], r"^\d+\.\d+\.\d+$")
        skill = (PLUGIN / "skills/check-cad/SKILL.md").read_text(encoding="utf-8")
        self.assertTrue(skill.startswith("---\nname: check-cad\ndescription: "))
        self.assertIn("absolute paths", skill)

    def test_pinned_cad_launcher_detects_offset_plate(self):
        servers = read_json(PLUGIN / ".mcp.json")["mcpServers"]
        self.assertEqual(list(servers), [PLUGIN.name])
        launch = servers[PLUGIN.name]
        package, *args = launch["args"]
        self.assertEqual(launch["command"], "uvx")
        self.assertEqual(package, f"{PLUGIN.name}@{agentic_mesh.__version__}")
        self.assertEqual(args, ["--cad", "--workspace", "~/.mesh-repair-workspace"])

        # Exercise the manifest flags against the code under test without
        # downloading a package or touching an existing user's workspace.
        src = str(Path(agentic_mesh.__file__).resolve().parents[1])
        with patch.dict(os.environ, PYTHONPATH=src):
            result = probe(sys.executable, ["-m", "agentic_mesh", "mcp", *args])
        self.assertEqual(result["measured_spacing"], 40.5)
        self.assertEqual(
            result["tools"], ["mesh_check", "mesh_compare", "mesh_deliver", "mesh_fix"]
        )
