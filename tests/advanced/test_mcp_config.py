"""Use the exact process arguments produced for a desktop MCP client."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class ConfigTests(unittest.TestCase):
    def test_generated_config_handshakes_and_lists_tools(self):
        with tempfile.TemporaryDirectory(prefix="mesh client ") as directory:
            launch = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "mesh_repair_advanced",
                    "mcp-config",
                    "--workspace",
                    "work area",
                    "--blender",
                    "blender bin",
                ],
                cwd=directory,
                check=True,
                capture_output=True,
                text=True,
                timeout=30,
            )
            server = json.loads(launch.stdout)["mcpServers"]["mesh-repair"]
            self.assertEqual(server["command"], os.path.abspath(sys.executable))
            self.assertEqual(
                server["args"][-1], str((Path(directory) / "blender bin").resolve())
            )
            self.assertIn(
                str((Path(directory) / "work area").resolve()), server["args"]
            )
            self.assertEqual(list(Path(directory).iterdir()), [])

            messages = [
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "initialize",
                    "params": {
                        "protocolVersion": "2025-11-25",
                        "capabilities": {},
                        "clientInfo": {"name": "onboarding-test", "version": "1"},
                    },
                },
                {"jsonrpc": "2.0", "method": "notifications/initialized"},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
            ]
            process = subprocess.run(
                [server["command"], *server["args"]],
                cwd=directory,
                check=True,
                input="".join(json.dumps(item) + "\n" for item in messages),
                capture_output=True,
                text=True,
                timeout=30,
            )
            initialized, tools = map(json.loads, process.stdout.splitlines())
            self.assertEqual(initialized["result"]["protocolVersion"], "2025-11-25")
            self.assertIn(
                "mesh_session_inspect",
                {tool["name"] for tool in tools["result"]["tools"]},
            )
