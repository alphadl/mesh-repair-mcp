"""Verify the optional plugins for Codex, Claude Code and GitHub Copilot CLI."""

import json
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np

import agentic_mesh
from agentic_mesh.plate_demo import write_stl
from agentic_mesh.probe import probe
from mesh_repair_advanced.agent_tools import dispatch_agent_tool

ROOT = Path(__file__).resolve().parents[1]
CAD = ROOT / "plugins/mesh-repair-mcp"
AUTO = ROOT / "plugins/mesh-repair-auto"
CORE = ROOT / "plugins/mesh-repair-core"


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def skill(plugin, name):
    return (plugin / "skills" / name / "SKILL.md").read_text(encoding="utf-8")


class ClientPluginTests(unittest.TestCase):
    def test_marketplace_resolves_both_self_contained_plugins(self):
        market = read_json(ROOT / ".claude-plugin/marketplace.json")
        self.assertEqual(market["name"], "alphadl-cad")
        entries = market["plugins"]
        self.assertCountEqual([p["name"] for p in entries], [CAD.name, AUTO.name])
        for plugin, name in [(CAD, "check-cad"), (AUTO, "auto-repair")]:
            with self.subTest(plugin=plugin.name):
                entry = next(p for p in entries if p["name"] == plugin.name)
                self.assertEqual(entry["source"], f"./plugins/{plugin.name}")
                manifest = read_json(plugin / ".claude-plugin/plugin.json")
                self.assertEqual(manifest["name"], plugin.name)
                self.assertEqual(manifest["version"], agentic_mesh.__version__)
                text = skill(plugin, name)
                self.assertTrue(text.startswith(f"---\nname: {name}\ndescription: "))
                self.assertIn("absolute paths", text)

    def launcher(self, plugin):
        servers = read_json(plugin / ".mcp.json")["mcpServers"]
        self.assertEqual(list(servers), [plugin.name])
        launch = servers[plugin.name]
        self.assertEqual(launch["command"], "uvx")
        return launch["args"]

    def check_launcher(self, mode, args):
        # Probe the local build with the manifest's MCP flags, replacing
        # workspace storage in the probe and avoiding package downloads.
        self.assertEqual(args, [f"--{mode}", "--workspace", "~/.mesh-repair-workspace"])
        src = str(Path(agentic_mesh.__file__).resolve().parents[1])
        with patch.dict(os.environ, PYTHONPATH=src):
            return probe(
                sys.executable, ["-m", "agentic_mesh", "mcp", *args], mode=mode
            )

    def test_copilot_core_plugin_checks_and_repairs_over_stdio(self):
        schema = "https://agent-plugins.org/schemas/1.0.0/"
        manifest = read_json(CORE / "plugin.json")
        self.assertEqual(manifest["$schema"], schema + "plugin.schema.json")
        self.assertEqual(manifest["name"], CORE.name)
        self.assertEqual(manifest["version"], agentic_mesh.__version__)
        self.assertTrue(skill(CORE, "verify-mesh").startswith("---\nname: verify-mesh\n"))
        config = read_json(CORE / "mcp.json")
        self.assertEqual(config["$schema"], schema + "mcp.schema.json")
        self.assertEqual(list(config["mcpServers"]), [CORE.name])
        launch = config["mcpServers"][CORE.name]
        self.assertEqual(launch["type"], "stdio")
        self.assertEqual(launch["command"], "uvx")
        package, *args = launch["args"]
        self.assertEqual(package, f"mesh-repair-mcp@{agentic_mesh.__version__}")
        result = self.check_launcher("core", args)
        self.assertEqual(result["measured_spacing"], 40.5)
        self.assertTrue(result["export_verified"])

    def test_pinned_cad_launcher_detects_offset_plate(self):
        package, *args = self.launcher(CAD)
        self.assertEqual(package, f"mesh-repair-mcp@{agentic_mesh.__version__}")
        result = self.check_launcher("cad", args)
        self.assertEqual(result["measured_spacing"], 40.5)
        self.assertEqual(
            result["tools"], ["mesh_check", "mesh_compare", "mesh_deliver", "mesh_fix"]
        )

    def test_auto_launcher_uses_the_release_package(self):
        self.assertEqual(
            self.launcher(AUTO)[0], f"mesh-repair-mcp@{agentic_mesh.__version__}"
        )

    def test_auto_launcher_checks_and_repairs_over_stdio(self):
        result = self.check_launcher("auto", self.launcher(AUTO)[1:])
        self.assertEqual(result["tools"], ["mesh_auto_repair", "mesh_check"])
        self.assertTrue(result["export_verified"])

    def test_bilingual_skill_examples_use_the_promised_tools(self):
        # Replay the example calls written in the skill, without an LLM or API key.
        text = skill(AUTO, "auto-repair")
        rows = re.findall(r"^\| (.*?) \| `(mesh_\w+)` \| `(\{.*?\})` \|$", text, re.M)
        intents = []
        for prompt, name, params in rows:
            with self.subTest(prompt=prompt), TemporaryDirectory() as tmp:
                language = "zh" if re.search(r"[\u4e00-\u9fff]", prompt) else "en"
                options = json.loads(params)
                if prompt.startswith(("Just check", "只检查")):
                    mode = "check"
                elif prompt.startswith(("Fix", "帮我修复")):
                    mode = "repair"
                else:
                    self.assertRegex(prompt, "inspection report|检查报告")
                    mode = "inspect"
                intents.append((language, mode))
                expected = (
                    {} if mode == "check" else {"mode": mode, "language": language}
                )
                self.assertEqual(options, expected)
                self.assertEqual(
                    name, "mesh_check" if mode == "check" else "mesh_auto_repair"
                )

                root = Path(tmp).resolve()
                source = root / "part.stl"
                vertices = np.array(
                    [[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]], dtype=float
                )
                faces = [[0, 2, 1], [0, 1, 3], [0, 3, 2], [1, 2, 3], [0, 2, 1]]
                write_stl(source, vertices[faces])
                original = source.read_bytes()
                reply = dispatch_agent_tool(
                    {"name": name, "arguments": {"input_path": str(source), **options}},
                    workspace_root=root / "workspace",
                )
                self.assertTrue(reply["ok"], reply)
                self.assertEqual(source.read_bytes(), original)
                result = reply["result"]
                if mode == "check":
                    self.assertEqual(set(root.iterdir()), {source})
                    continue
                self.assertTrue(Path(result["report_path"]).is_file())
                report = read_json(Path(result["json_path"]))
                self.assertEqual(report["language"], language)
                self.assertEqual(report["acceptance"], {})
                self.assertEqual(result["export_verified"], mode == "repair")
                if mode == "repair":
                    self.assertTrue(Path(result["output_path"]).is_file())
                else:
                    self.assertIsNone(result["output_path"])
        self.assertCountEqual(
            intents,
            [
                (lang, mode)
                for lang in ("zh", "en")
                for mode in ("check", "inspect", "repair")
            ],
        )
