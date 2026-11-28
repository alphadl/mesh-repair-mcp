"""Consumers must see only callable tools and must never modify registry state."""

import tempfile
import unittest

from mesh_repair_advanced import ToolFamily, get_tool, list_tools
from mesh_repair_advanced.agent_tools import dispatch_agent_tool, list_agent_tools
from mesh_repair_advanced.mcp_server import MCPServer
from mesh_repair_advanced.tools import dispatch_tool, list_repair_tools


class ToolRegistryTests(unittest.TestCase):
    def test_mutating_discovery_result_cannot_weaken_argument_limits(self):
        spec = get_tool("mesh_session_inspect")
        spec.parameters["properties"]["limit"]["maximum"] = 5000
        reply = dispatch_agent_tool(
            {"name": spec.name, "arguments": {"session_id": "0" * 32, "limit": 2000}}
        )
        self.assertFalse(reply["ok"])
        self.assertIn("arguments.limit", reply["error"]["message"])
        self.assertEqual(
            get_tool(spec.name).parameters["properties"]["limit"]["maximum"], 1000
        )

    def test_real_mcp_handshake_advertises_the_public_catalog(self):
        with tempfile.TemporaryDirectory() as root:
            server = MCPServer(workspace_root=root)

            def request(method, params):
                return server.handle(
                    {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
                )

            request(
                "initialize",
                {
                    "protocolVersion": "2025-11-25",
                    "clientInfo": {"name": "catalog", "version": "1"},
                    "capabilities": {},
                },
            )
            server.handle({"jsonrpc": "2.0", "method": "notifications/initialized"})
            advertised = request("tools/list", {})["result"]["tools"]
        by_name = {t["name"]: t for t in advertised}
        self.assertEqual(list(by_name), [spec.name for spec in list_tools()])
        for spec in list_tools():
            wire = by_name[spec.name]
            self.assertEqual(wire["_meta"]["agentic-mesh/family"], spec.family.value)
            self.assertEqual(wire["inputSchema"], spec.parameters)
        self.assertEqual(
            list_agent_tools(), [spec.as_function() for spec in list_tools()]
        )
        for spec in list_repair_tools():
            self.assertEqual(spec, get_tool(spec["name"]).as_function())

    def test_permission_gate_applies_to_discovery_lookup_and_call(self):
        name = "mesh_build_from_code"
        self.assertNotIn(name, {spec.name for spec in list_tools()})
        with self.assertRaisesRegex(ValueError, "disabled"):
            get_tool(name)
        enabled = list_tools(ToolFamily.MODELING, allow_code_execution=True)
        self.assertIn(name, {spec.name for spec in enabled})
        self.assertTrue(
            get_tool(name, allow_code_execution=True).requires_code_execution
        )
        reply = dispatch_agent_tool({"name": name, "arguments": {}})
        self.assertFalse(reply["ok"])
        self.assertIn("disabled", reply["error"]["message"])
        with self.assertRaises(ValueError):
            list_tools(allow_code_execution="false")

    def test_file_and_agent_dispatch_identify_the_same_invalid_field(self):
        request = {
            "name": "mesh_repair",
            "arguments": {
                "input_path": "source.npz",
                "output_path": "target.npz",
                "policy": {"max_steps": 101},
            },
        }
        for dispatch in [dispatch_tool, dispatch_agent_tool]:
            with self.subTest(dispatch=dispatch.__name__):
                reply = dispatch(request)
                self.assertFalse(reply["ok"])
                self.assertIn("arguments.policy.max_steps", reply["error"]["message"])


if __name__ == "__main__":
    unittest.main()
