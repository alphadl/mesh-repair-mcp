"""Protocol tests use injected trivial functions; no geometry success is mocked."""

from __future__ import annotations
import base64
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from mesh_repair_advanced.mcp_server import (
    MCPServer,
    MAX_MESSAGE_BYTES,
    VERSION_KEY,
    CLIENT_CAPABILITIES_KEY,
)


def meta(version="2026-07-28"):
    return {"_meta": {VERSION_KEY: version, CLIENT_CAPABILITIES_KEY: {}}}


def definitions(allow_code_execution=False):
    result = [
        {
            "name": "echo",
            "description": "Test echo",
            "parameters": {
                "type": "object",
                "properties": {"value": {}},
                "additionalProperties": False,
            },
        },
        {
            "name": "failure",
            "description": "Test failure",
            "parameters": {"type": "object", "additionalProperties": False},
        },
    ]
    if allow_code_execution:
        result.append({"name": "code", "parameters": {"type": "object"}})
    return result


def dispatch(request):
    if request["name"] == "failure":
        return {
            "ok": False,
            "error": {"code": "test_failure", "message": "Action rejected"},
        }
    print("A backend log must never reach protocol stdout")
    return {"ok": True, "result": {"echo": request["arguments"].get("value")}}


class MCPTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.server = MCPServer(
            workspace_root=self.tmp.name, dispatcher=dispatch, tool_provider=definitions
        )

    def call(self, method, params=None, id=1):
        return self.server.handle(
            {"jsonrpc": "2.0", "id": id, "method": method, "params": params or {}}
        )

    def initialize(self, version="2025-11-25"):
        reply = self.call(
            "initialize",
            {
                "protocolVersion": version,
                "capabilities": {},
                "clientInfo": {"name": "test", "version": "1"},
            },
        )
        self.assertIn("result", reply)
        self.assertIsNone(
            self.server.handle(
                {"jsonrpc": "2.0", "method": "notifications/initialized"}
            )
        )
        return reply

    def test_legacy_initialize_and_version_fallback(self):
        self.assertEqual(
            self.initialize("future-version")["result"]["protocolVersion"], "2025-11-25"
        )
        result = self.call("tools/list")["result"]
        self.assertIn("tools", result)
        self.assertNotIn("resultType", result)
        self.assertEqual(self.call("initialize", {})["error"]["code"], -32600)

    def test_preinitialize_is_not_function_tool_jsonl(self):
        self.assertEqual(self.call("tools/list")["error"]["code"], -32002)
        self.assertEqual(
            self.server.handle({"name": "echo", "arguments": {}})["error"]["code"],
            -32600,
        )

    def test_initialize_params_validation(self):
        self.assertEqual(
            self.call("initialize", {"protocolVersion": "2025-11-25"})["error"]["code"],
            -32602,
        )

    def test_modern_discover_metadata_and_cache_contract(self):
        reply = self.call("server/discover", meta())["result"]
        self.assertIn("2026-07-28", reply["supportedVersions"])
        self.assertEqual(reply["resultType"], "complete")
        self.assertEqual(reply["cacheScope"], "private")
        self.assertIsInstance(reply["ttlMs"], int)
        result = self.call("tools/list", meta())["result"]
        self.assertEqual(result["resultType"], "complete")
        self.assertIn("inputSchema", result["tools"][0])

    def test_modern_request_is_stateless(self):
        self.assertIn("result", self.call("tools/list", meta()))
        self.assertEqual(self.call("tools/list")["error"]["code"], -32002)

    def test_unsupported_modern_version_and_missing_capabilities(self):
        err = self.call("tools/list", meta("2099-01-01"))["error"]
        self.assertEqual(err["code"], -32022)
        self.assertIn("2025-11-25", err["data"]["supported"])
        err = self.call("tools/list", {"_meta": {VERSION_KEY: "2026-07-28"}})["error"]
        self.assertEqual(err["code"], -32602)

    def test_unknown_method_or_tool_are_protocol_errors(self):
        self.initialize()
        self.assertEqual(self.call("nope")["error"]["code"], -32601)
        self.assertEqual(
            self.call("tools/call", {"name": "nope"})["error"]["code"], -32602
        )
        self.assertEqual(
            self.call("tools/call", {"name": "echo", "arguments": []})["error"]["code"],
            -32602,
        )

    def test_tool_execution_errors_are_model_visible(self):
        result = self.call("tools/call", {**meta(), "name": "failure"})["result"]
        self.assertTrue(result["isError"])
        self.assertEqual(result["structuredContent"]["error"]["code"], "test_failure")

    def test_success_text_and_structured_content(self):
        result = self.call(
            "tools/call", {**meta(), "name": "echo", "arguments": {"value": 42}}
        )["result"]
        self.assertFalse(result["isError"])
        self.assertEqual(result["structuredContent"], {"echo": 42})
        self.assertEqual(json.loads(result["content"][0]["text"]), {"echo": 42})

    def test_older_protocol_omits_structured_content(self):
        self.initialize("2024-11-05")
        result = self.call("tools/call", {"name": "echo", "arguments": {"value": 1}})[
            "result"
        ]
        self.assertNotIn("structuredContent", result)

    def test_notifications_and_pings(self):
        self.assertIsNone(
            self.server.handle(
                {
                    "jsonrpc": "2.0",
                    "method": "notifications/cancelled",
                    "params": {"requestId": 2},
                }
            )
        )
        self.assertEqual(self.call("ping")["result"], {})

    def test_stdio_parse_error_recovers_and_never_responds_to_notifications(self):
        messages = (
            b"not-json\n"
            + json.dumps(
                {"jsonrpc": "2.0", "method": "notifications/initialized"}
            ).encode()
            + b"\n"
            + json.dumps({"jsonrpc": "2.0", "id": 3, "method": "ping"}).encode()
            + b"\n"
        )
        output = io.StringIO()
        self.assertEqual(self.server.serve(io.BytesIO(messages), output), 0)
        replies = [json.loads(x) for x in output.getvalue().splitlines()]
        self.assertEqual(len(replies), 2)
        self.assertEqual(replies[0]["error"]["code"], -32700)
        self.assertEqual(replies[1]["id"], 3)

    def test_nonfinite_json_and_oversized_input_rejected(self):
        output = io.StringIO()
        self.server.serve(
            io.BytesIO(b'{"jsonrpc":"2.0","id":NaN,"method":"ping"}\n'), output
        )
        self.assertEqual(json.loads(output.getvalue())["error"]["code"], -32700)
        output = io.StringIO()
        code = self.server.serve(io.BytesIO(b"x" * (MAX_MESSAGE_BYTES + 1)), output)
        self.assertEqual(code, 2)

    def test_image_content_is_bounded_to_workspace(self):
        image = Path(self.tmp.name) / "view.png"
        image.write_bytes(b"\x89PNG\r\n\x1a\nTEST")
        self.assertEqual(
            len(self.server._images({"images": [{"path": str(image)}]})), 1
        )
        outside = Path(self.tmp.name).parent / "outside_mesh_image.png"
        try:
            outside.write_bytes(image.read_bytes())
            self.assertEqual(
                self.server._images({"images": [{"path": str(outside)}]}), []
            )
        finally:
            outside.unlink(missing_ok=True)

    def test_code_tools_are_not_advertised_by_default(self):
        result = self.call("tools/list", meta())["result"]
        self.assertNotIn("code", [t["name"] for t in result["tools"]])
        with self.assertRaises(ValueError):
            MCPServer(workspace_root=self.tmp.name, allow_code_execution="false")

    def test_actual_stdio_process_handshake(self):
        requests = [
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-11-25",
                    "capabilities": {},
                    "clientInfo": {"name": "test", "version": "1"},
                },
            },
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "ping"},
            {"jsonrpc": "2.0", "id": 3, "method": "server/discover", "params": meta()},
        ]
        process = subprocess.run(
            [
                sys.executable,
                "-m",
                "mesh_repair_advanced.mcp_server",
                "--workspace",
                self.tmp.name,
            ],
            input="".join(json.dumps(x) + "\n" for x in requests),
            capture_output=True,
            text=True,
            timeout=20,
        )
        self.assertEqual(process.returncode, 0, process.stderr)
        replies = [json.loads(x) for x in process.stdout.splitlines()]
        self.assertEqual([x["id"] for x in replies], [1, 2, 3])
        self.assertEqual(replies[-1]["result"]["resultType"], "complete")

    @unittest.skipUnless(
        importlib.util.find_spec("mesh_repair_advanced.agent_tools"),
        "agent tool integration not written yet",
    )
    def test_actual_agent_tool_worker(self):
        from mesh_repair_advanced.agent_tools import list_agent_tools

        tools = list_agent_tools()
        names = {x["name"] for x in tools}
        self.assertIn("mesh_capabilities", names)
        requests = [
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {
                    **meta(),
                    "name": "mesh_capabilities",
                    "arguments": {"backend": "numpy"},
                },
            }
        ]
        process = subprocess.run(
            [
                sys.executable,
                "-m",
                "mesh_repair_advanced.mcp_server",
                "--workspace",
                self.tmp.name,
            ],
            input=json.dumps(requests[0]) + "\n",
            capture_output=True,
            text=True,
            timeout=25,
        )
        reply = json.loads(process.stdout)
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertFalse(reply["result"]["isError"], reply)


if __name__ == "__main__":
    unittest.main()
