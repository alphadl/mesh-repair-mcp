"""Exercise an agent's first session through the installed CLI and stdio transport."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from agentic_mesh.geometry import Surface
from agentic_mesh.interfaces import StdioSession, tool_catalog
from agentic_mesh.io import load_mesh
from agentic_mesh.workspace import Workspace


def _request(number, method, params=None):
    return {"jsonrpc": "2.0", "id": number, "method": method, "params": params or {}}


def _call(number, name, **arguments):
    return _request(number, "tools/call", {"name": name, "arguments": arguments})


HELLO = _request(
    1,
    "initialize",
    {
        "protocolVersion": "2025-06-18",
        "clientInfo": {"name": "integration", "version": "1"},
        "capabilities": {},
    },
)
INITIALIZED = {"jsonrpc": "2.0", "method": "notifications/initialized"}


class InterfaceTests(unittest.TestCase):
    def run_cli(self, *args):
        result = subprocess.run(
            [sys.executable, "-m", "agentic_mesh.interfaces", *map(str, args)],
            text=True,
            capture_output=True,
            timeout=25,
            check=True,
        )
        return json.loads(result.stdout)

    def test_demo_resumes_over_generated_mcp_configuration(self):
        with tempfile.TemporaryDirectory() as place:
            root = Path(place)
            report = self.run_cli("demo", "--out-dir", root / "first review")
            ws_path = Path(report["workspace"])
            session = report["session_id"]
            config = self.run_cli("mcp-config", "--workspace", ws_path)["mcpServers"][
                "mesh-repair-mcp"
            ]
            export = root / "agent candidate.obj"
            messages = [
                _request(0, "tools/list"),
                HELLO,
                INITIALIZED,
                _request(2, "tools/list"),
                _call(3, "mesh_inspect", session_id=session),
                _call(4, "mesh_export", session_id=session, output=str(export)),
                _call(
                    5,
                    "mesh_export",
                    session_id=session,
                    output=str(export),
                    accept_review=True,
                ),
                _call(
                    6,
                    "mesh_export",
                    session_id=session,
                    output=str(export),
                    accept_review=True,
                ),
                _call(
                    7,
                    "mesh_undo",
                    session_id=session,
                    expected_version=report["version"] + 999,
                ),
            ]
            output = subprocess.run(
                [config["command"], *config["args"]],
                input="".join(json.dumps(message) + "\n" for message in messages),
                capture_output=True,
                text=True,
                check=True,
                timeout=25,
            )
            replies = {
                msg["id"]: msg for msg in map(json.loads, output.stdout.splitlines())
            }
            self.assertIn("error", replies[0])
            self.assertEqual(replies[1]["result"]["protocolVersion"], "2025-06-18")
            self.assertEqual(replies[2]["result"]["tools"], tool_catalog())
            inspection = replies[3]["result"]["structuredContent"]
            for key in ("version", "status", "current", "digest"):
                self.assertEqual(inspection[key], report[key])
            self.assertTrue(replies[4]["result"]["isError"])
            self.assertFalse(replies[5]["result"]["isError"])
            self.assertEqual(load_mesh(export).digest, inspection["digest"])
            self.assertTrue(replies[6]["result"]["isError"])
            self.assertTrue(replies[7]["result"]["isError"])

    def test_export_can_bind_approval_to_the_revision_that_was_inspected(self):
        with tempfile.TemporaryDirectory() as place:
            root = Path(place)
            report = self.run_cli("demo", "--out-dir", root / "first")
            sid = report["session_id"]
            config = self.run_cli("mcp-config", "--workspace", report["workspace"])[
                "mcpServers"
            ]["mesh-repair-mcp"]

            def client(*calls):
                requests = [HELLO, INITIALIZED, *calls]
                reply = subprocess.run(
                    [config["command"], *config["args"]],
                    check=True,
                    timeout=25,
                    input="".join(json.dumps(request) + "\n" for request in requests),
                    capture_output=True,
                    text=True,
                )
                return [
                    json.loads(line)["result"] for line in reply.stdout.splitlines()
                ][1:]

            (seen,) = client(_call(2, "mesh_inspect", session_id=sid))
            version = seen["structuredContent"]["version"]
            (changed,) = client(
                _call(2, "mesh_undo", session_id=sid, expected_version=version)
            )
            fresh = changed["structuredContent"]
            output = root / "stale-review.obj"
            stale, wrong_type, valid = client(
                _call(
                    2,
                    "mesh_export",
                    session_id=sid,
                    output=str(output),
                    accept_review=True,
                    expected_version=version,
                ),
                _call(
                    3,
                    "mesh_export",
                    session_id=sid,
                    output=str(output),
                    accept_review=True,
                    expected_version=True,
                ),
                _call(
                    4,
                    "mesh_export",
                    session_id=sid,
                    output=str(root / "approved.obj"),
                    accept_review=True,
                    expected_version=fresh["version"],
                ),
            )
            self.assertEqual(stale["structuredContent"]["code"], "stale_version")
            self.assertIn("mesh_inspect", stale["structuredContent"]["next_step"])
            self.assertTrue(wrong_type["isError"])
            self.assertFalse(output.exists())
            self.assertEqual(valid["structuredContent"]["digest"], fresh["digest"])
            self.assertEqual(load_mesh(root / "approved.obj").digest, fresh["digest"])

    def test_candidate_decisions_and_schema_errors(self):
        with tempfile.TemporaryDirectory() as place:
            ws = Workspace(place)
            origin = Surface([(0, 0, 0), (0, 1, 0), (1, 0, 0), (5, 5, 5)], [(0, 2, 1)])
            sid = ws.open(origin)
            server = StdioSession(ws)
            server.handle(HELLO)
            server.handle(INITIALIZED)

            def invoke(tool, **args):
                reply = server.handle(_call(1, tool, session_id=sid, **args))
                return reply["result"]

            proposal = invoke("mesh_propose", action="compact")["structuredContent"]
            result = invoke("mesh_reject", candidate_id=proposal["candidate_id"])
            self.assertFalse(result["isError"])
            self.assertEqual(ws.surface(sid).digest, origin.digest)
            proposal = invoke("mesh_propose", action="compact")["structuredContent"]
            self.assertFalse(
                invoke("mesh_accept", candidate_id=proposal["candidate_id"])["isError"]
            )
            self.assertNotEqual(ws.surface(sid).digest, origin.digest)
            self.assertTrue(invoke("mesh_undo", expected_version=True)["isError"])
            self.assertTrue(
                invoke("mesh_inspect", incidental_field="refuse")["isError"]
            )
            self.assertTrue(
                invoke("mesh_export", output="refuse.obj", accept_review="false")[
                    "isError"
                ]
            )
            state = ws.inspect(sid)
            self.assertFalse(
                invoke("mesh_undo", expected_version=state["version"])["isError"]
            )
            self.assertEqual(ws.surface(sid).digest, origin.digest)
            self.assertTrue(invoke("mesh_trace")["structuredContent"]["events"])

    def test_configuration_generation_creates_no_workspace(self):
        with tempfile.TemporaryDirectory() as place:
            path = Path(place) / "not created"
            config = self.run_cli("mcp-config", "--workspace", path)["mcpServers"][
                "mesh-repair-mcp"
            ]
            self.assertEqual(config["command"], sys.executable)
            self.assertEqual(config["args"][-1], str(path.resolve()))
            self.assertFalse(path.exists())

    def test_stdio_rejects_duplicate_json_keys_and_stays_alive(self):
        with tempfile.TemporaryDirectory() as place:
            root = Path(place)
            config = self.run_cli("mcp-config", "--workspace", root / "ws")[
                "mcpServers"
            ]["mesh-repair-mcp"]
            from agentic_mesh.plate_demo import plate, write_stl

            stl = root / "nominal.stl"
            write_stl(stl, plate())
            dup_top = (
                '{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"mesh_check",'
                f'"arguments":{{"input_path":{json.dumps(str(stl))},'
                '"acceptance":{"expected_components":2,"expected_components":1}}}}'
            )
            dup_hole = (
                '{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"mesh_check",'
                f'"arguments":{{"input_path":{json.dumps(str(stl))},'
                '"acceptance":{"expected_holes":[{"center":[-20,0],"diameter":5,"diameter":6,"tolerance":0.05}]}}}}'
            )
            valid_two_holes = (
                '{"jsonrpc":"2.0","id":4,"method":"tools/call","params":{"name":"mesh_check",'
                f'"arguments":{{"input_path":{json.dumps(str(stl))},'
                '"acceptance":{"expected_components":1,"expected_holes":['
                '{"center":[-20,0],"diameter":5,"tolerance":0.05},'
                '{"center":[20,0],"diameter":5,"tolerance":0.05}]}}}}'
            )
            raw_lines = [
                json.dumps(HELLO),
                json.dumps(INITIALIZED),
                dup_top,
                dup_hole,
                valid_two_holes,
                json.dumps(_request(5, "ping")),
            ]
            output = subprocess.run(
                [config["command"], *config["args"]],
                input="\n".join(raw_lines) + "\n",
                capture_output=True,
                text=True,
                check=True,
                timeout=25,
            )
            replies = [json.loads(line) for line in output.stdout.splitlines()]
            self.assertEqual(len(replies), 5)
            self.assertEqual(replies[0]["id"], 1)
            self.assertEqual(replies[1]["error"]["code"], -32700)
            self.assertIsNone(replies[1]["id"])
            self.assertEqual(replies[2]["error"]["code"], -32700)
            self.assertIsNone(replies[2]["id"])
            self.assertEqual(replies[3]["id"], 4)
            self.assertFalse(replies[3]["result"]["isError"])
            self.assertEqual(replies[4]["id"], 5)
            self.assertEqual(replies[4]["result"], {})
