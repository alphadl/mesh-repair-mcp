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
from mesh_repair_advanced.auto_repair import auto_repair
from mesh_repair_advanced.backends.numpy_backend import NumpyBackend
from mesh_repair_advanced.cad import mesh_check
from mesh_repair_advanced.io import AssetIOError, load_mesh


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

    def server(self, cad=True, project_dir=None, **mode):
        server = StdioSession(
            Workspace(self.workspace),
            cad=cad,
            project_dir=project_dir,
            allow_code_execution=True,
            **mode,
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

    def test_check_offers_an_executable_cleanup_without_writing(self):
        self.write(self.faces + [self.faces[0]])
        original = self.input.read_bytes()
        args = dict(input_path=str(self.input.resolve()), profile="surface",
                    acceptance={"expected_components": 1})
        for mode in ({}, {"auto": True}, {"core": True}, {"cad": True}):
            with self.subTest(mode=mode):
                server = self.server(**({"cad": False} | mode))
                before = set(self.root.rglob("*"))
                reply = self.rpc(server, "mesh_check", **args)["result"]
                self.assertEqual(set(self.root.rglob("*")), before)
                report = reply["structuredContent"]
                self.assertEqual(json.loads(reply["content"][0]["text"]), report)
                self.assertEqual(report["status"], "failed")
                name = "mesh_fix" if mode.get("cad") else "mesh_auto_repair"
                self.assertIn(name, report["next_step"])
                catalog = {t["name"]: t for t in tool_catalog(**mode)}
                self.assertIn(name, catalog["mesh_check"]["description"])
                option = report["repair_option"]
                self.assertEqual(option["name"], name)
                self.assertEqual(option["arguments"], args)
                if mode.get("cad"):
                    self.assertNotIn("mesh_auto_repair", report["next_step"])
                else:
                    reply = self.rpc(server, name, **option["arguments"])["result"]
                    result = reply["structuredContent"]
                    self.assertEqual(result["status"], "ready")
                    self.assertTrue(result["export_verified"])
                    saved = mesh_check(**(args | {"input_path": result["output_path"]}))
                    self.assertEqual(saved["status"], "ready")
                self.assertEqual(self.input.read_bytes(), original)

    def test_cleanup_preserves_the_drawing_or_omits_the_option(self):
        from agentic_mesh.plate_demo import write_stl

        source = self.root.resolve() / "part.stl"
        mesh = load_mesh(self.input)
        triangles = mesh.vertices[mesh.faces]
        triangles[0] = triangles[0, ::-1]
        write_stl(source, triangles)
        server = self.server(cad=False)
        request = "1x1x1 mm plate, tolerance 0.01 mm"
        plan = mesh_check(requirements=request)["plan"]
        for drawing in ({"plan": plan}, {"requirements": request}):
            args = dict(input_path=str(source), profile="solid", **drawing)
            reply = self.rpc(server, "mesh_check", **args)["result"]["structuredContent"]
            self.assertEqual(reply["repair_option"]["arguments"],
                             dict(args, expected_plan_id=plan["id"]))
            cad = self.rpc(self.server(), "mesh_check", **args)["result"]
            self.assertFalse(cad["isError"])
            self.assertNotIn("repair_option", cad["structuredContent"])

    def test_check_only_routes_isolated_cleanup_defects(self):
        server = self.server(cad=False)
        reference = self.root / "reference.npz"
        reference.write_bytes(self.input.read_bytes())
        flipped = [self.faces[0][::-1], *self.faces[1:]]
        for faces, options, offered in (
            (flipped, {}, True),
            (self.faces, {}, False),
            (self.faces[:-1], {}, False),
            (flipped, {"acceptance": {"expected_components": 2}}, False),
            (flipped, {"acceptance": {"max_tests": 1}}, False),
            (flipped, {"reference_path": str(reference)}, False),
        ):
            with self.subTest(faces=faces, options=options):
                self.write(faces)
                reply = self.rpc(
                    server, "mesh_check", input_path=str(self.input.resolve()), **options
                )["result"]
                self.assertFalse(reply["isError"])
                self.assertEqual("repair_option" in reply["structuredContent"], offered)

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

    def test_reference_enforces_deviation_by_default_in_cli_and_mcp(self):
        from agentic_mesh.plate_demo import plate, write_stl

        reference = self.root / "nominal.stl"
        shifted = self.root / "offset.stl"
        write_stl(reference, plate())
        write_stl(shifted, plate(dx=0.5))
        code, stdout = self.cli("check", shifted, "--reference", reference, "--json")
        checked = json.loads(stdout)
        self.assertEqual((code, checked["status"]), (1, "failed"))
        self.assertEqual(checked["scope"], "declared_geometry")
        self.assertGreater(checked["checks"]["surface_distance"]["sampled_max"], .4)
        auto = auto_repair(shifted, mode="inspect", reference_path=reference)
        result = self.rpc(
            self.server(project_dir=self.root.resolve()), "mesh_check",
            input_path=shifted.name, reference_path=reference.name,
        )["result"]["structuredContent"]
        for key in ("surface_distance", "normal_deviation"):
            self.assertEqual(checked["checks"][key]["threshold"], 0)
            self.assertEqual(checked["checks"][key], auto["before"]["checks"][key])
            self.assertEqual(checked["checks"][key], result["checks"][key])

    def test_check_rejects_self_and_aliases_but_accepts_independent_equal_files(self):
        reference = self.root / "independent.npz"
        reference.write_bytes(self.input.read_bytes())
        options = {"expected_genus": 0}
        result = mesh_check(self.input, reference_path=reference, acceptance=options)
        self.assertEqual(result["status"], "ready")
        self.assertTrue(result["checks"]["surface_distance"]["exact_pass"])
        self.assertEqual(options, {"expected_genus": 0})
        server = self.server(project_dir=self.root.resolve())
        linked = self.root / "linked.npz"
        os.link(self.input, linked)
        for path in (self.input, linked):
            with self.subTest(path=path):
                code, stdout = self.cli("check", self.input, "--reference", path, "--json")
                self.assertEqual(code, 2)
                self.assertIn("independent reference", json.loads(stdout)["error"])
                result = self.rpc(
                    server, "mesh_check", input_path=self.input.name,
                    reference_path=path.name, acceptance={"max_surface_distance": .1},
                )["result"]
                self.assertTrue(result["isError"])
                self.assertIn("independent reference", json.dumps(result))

    def test_reference_does_not_invent_a_second_declared_limit(self):
        reference = self.root / "original.npz"
        reference.write_bytes(self.input.read_bytes())
        for option, check, omitted in (
            ("max_surface_distance", "surface_distance", "normal_deviation"),
            ("max_normal_angle_degrees", "normal_deviation", "surface_distance"),
        ):
            with self.subTest(option=option):
                options = {option: .1}
                data = mesh_check(self.input, reference_path=reference, acceptance=options)
                self.assertEqual(data["checks"][check]["threshold"], .1)
                self.assertNotIn(omitted, data["checks"])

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

    def test_repair_branch_comparison_rejects_repeated_ids(self):
        self.write([self.faces[0][::-1], *self.faces[1:]])
        server = self.server()
        fixed = self.rpc(
            server, "mesh_fix", input_path=str(self.input), acceptance={"expected_genus": 0}
        )["result"]
        self.assertFalse(fixed["isError"])
        fixed = fixed["structuredContent"]
        self.assertEqual(fixed["status"], "ready")
        parent = fixed["original_session_id"]
        candidate = fixed["session_id"]
        paths = list((self.workspace / "advanced" / "jobs").glob("*.jsonl"))
        self.assertEqual(len(paths), 1)
        log = paths[0]

        for ids in ([candidate, candidate], [parent, candidate, parent]):
            with self.subTest(ids=ids):
                before = log.read_bytes()
                reply = self.rpc(server, "mesh_compare", session_ids=ids)["result"]
                # Reject without adding any finalize event or other audit record.
                self.assertEqual((reply["isError"], log.read_bytes() == before), (True, True))
                self.assertIn(
                    "distinct session IDs", reply["structuredContent"]["error"]["message"]
                )

        # The normal, distinct parent/candidate comparison still records delivery verdicts.
        before = log.read_bytes()
        comparison = self.rpc(
            server, "mesh_compare", session_ids=[parent, candidate]
        )["result"]
        self.assertFalse(comparison["isError"])
        by_id = {
            row["session_id"]: row for row in comparison["structuredContent"]["candidates"]
        }
        self.assertEqual(by_id[parent]["delivery_status"], "failed")
        self.assertEqual(by_id[candidate]["delivery_status"], "ready")
        added = [json.loads(line) for line in log.read_bytes()[len(before):].splitlines()]
        self.assertCountEqual(
            [row["session_id"] for row in added if row["kind"] == "finalize"],
            [parent, candidate],
        )

    def test_repair_branch_comparison_schema_requires_distinct_ids(self):
        for tools in (tool_catalog(), tool_catalog(cad=True), tool_catalog(core=True)):
            compare = next(tool for tool in tools if tool["name"] == "mesh_compare")
            schema = compare["inputSchema"]["properties"]["session_ids"]
            self.assertEqual((schema["minItems"], schema["maxItems"]), (2, 16))
            self.assertTrue(schema.get("uniqueItems"))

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

    def test_auto_and_staged_delivery_agree_on_downloadable_plates(self):
        from agentic_mesh.plate_demo import CONTRACT, plate, write_stl

        # Match scripts/build_auto_page.py, including mixed winding and a repeat.
        bracket = plate()
        bracket[2::12] = bracket[2::12, ::-1]
        for name, triangles, status in [
            ("bracket", np.concatenate([bracket, bracket[:1]]), "ready"),
            ("offset", plate(dx=0.5), "failed"),
        ]:
            with self.subTest(name=name):
                source = self.root / f"{name}.stl"
                write_stl(source, triangles)
                before = source.read_bytes()
                auto = auto_repair(source, acceptance=CONTRACT)
                fixed = self.tool(
                    "mesh_fix", input_path=str(source), acceptance=CONTRACT
                )["result"]
                self.assertEqual((auto["status"], fixed["status"]), (status, status))
                self.assertTrue(auto["guard"]["exact_indexed_surface"])
                self.assertIs(fixed["exact_indexed_surface"], True)
                compared = self.tool("mesh_compare", session_ids=fixed["session_ids"])
                candidates = {c["session_id"]: c for c in compared["result"]["candidates"]}
                candidate = candidates[fixed["session_id"]]
                self.assertEqual(candidate["delivery_status"], status)
                self.assertEqual(candidate["evidence_id"], fixed["evidence_id"])
                target = self.root / f"{name}-delivered.stl"
                receipt = self.tool(
                    "mesh_deliver", session_id=fixed["session_id"],
                    expected_version=fixed["version"], output_path=str(target),
                )
                self.assertEqual(source.read_bytes(), before)
                if status == "ready":
                    self.assertTrue(receipt["ok"])
                    self.assertEqual(target.read_bytes(), Path(auto["output_path"]).read_bytes())
                    self.assertEqual(mesh_check(target, acceptance=CONTRACT)["status"], "ready")
                else:
                    self.assertIn("holes", fixed["failed_checks"])
                    self.assertFalse(receipt["ok"])
                    self.assertFalse(target.exists())
                    self.assertIsNone(auto["output_path"])

    def test_small_displacement_requires_review_even_after_reopening(self):
        self.write([self.faces[0][::-1], *self.faces[1:]])
        apply = NumpyBackend.apply

        def moved(backend, mesh, op, parameters):
            candidate = apply(backend, mesh, op, parameters)
            if op == "orient":
                candidate.vertices[0, 0] += 1e-6
            return candidate

        with patch.object(NumpyBackend, "apply", moved):
            fixed = self.tool("mesh_fix", input_path=str(self.input))["result"]
        self.assertEqual(fixed["edit_status"], "accepted")
        self.assertIs(fixed["exact_indexed_surface"], False)
        self.assertEqual(fixed["status"], "needs_review")
        self.assertIn("indexed triangle surface", " ".join(fixed["review_reasons"]))
        target = self.root / "moved.stl"
        receipt = self.tool(
            "mesh_deliver", session_id=fixed["session_id"],
            expected_version=fixed["version"], output_path=str(target),
        )
        self.assertFalse(receipt["ok"])
        self.assertFalse(target.exists())

    def test_unsupported_glb_has_cli_and_full_catalog_guidance(self):
        glb = self.root / "model.GLB"
        glb.write_bytes(b"unsupported")
        with patch("mesh_repair_advanced.cad.load_mesh", side_effect=AssetIOError("unsupported")):
            for function in (auto_repair, mesh_check):
                with self.subTest(tool=function.__name__), self.assertRaises(ValueError) as error:
                    function(glb)
                self.assertIn("mesh-repair glb model.glb --out-dir", str(error.exception))
                self.assertIn("mesh_glb_audit", str(error.exception))
                self.assertIn("Full", str(error.exception))
        with self.assertRaises(AssetIOError) as error:
            mesh_check(self.root / "missing.glb")
        self.assertEqual(error.exception.code, "input_not_found")

    def test_delivery_never_waives_failed_or_incomplete_checks(self):
        self.write(self.faces + self.faces[:1])
        for contract, status in [
            ({"expected_components": 2}, "failed"),
            ({"max_tests": 1}, "needs_review"),
        ]:
            fixed = self.tool(
                "mesh_fix", input_path=str(self.input), acceptance=contract
            )["result"]
            self.assertEqual(fixed["status"], status)
            self.assertIs(fixed["exact_indexed_surface"], True)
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


class CheckRevisionsExampleTests(unittest.TestCase):
    def setUp(self):
        import tempfile

        self.temp = tempfile.TemporaryDirectory(prefix="check-revisions-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.repo = Path(__file__).resolve().parents[1]
        self.script = self.repo / "examples" / "integrations" / "check_revisions.py"
        self.contract = self.repo / "examples" / "cad" / "plate.json"

    def _make_plates(self):
        from agentic_mesh.plate_demo import plate, write_stl

        offset = self.root / "offset.stl"
        nominal = self.root / "nominal.stl"
        write_stl(offset, plate(dx=0.5))
        write_stl(nominal, plate())
        return offset, nominal

    def _run(self, contract, *inputs):
        import subprocess

        return subprocess.run(
            [
                sys.executable,
                str(self.script),
                "--contract",
                str(contract),
                *[str(item) for item in inputs],
            ],
            capture_output=True,
            text=True,
        )

    def test_mixed_batch_reports_failed_error_ready_in_order(self):
        offset, nominal = self._make_plates()
        malformed = self.root / "malformed.stl"
        malformed.write_bytes(b"not a valid stl file\x00")
        before = {p: p.read_bytes() for p in (offset, malformed, nominal)}

        proc = self._run(self.contract, offset, malformed, nominal)
        self.assertNotEqual(proc.returncode, 0)
        rows = [json.loads(line) for line in proc.stdout.splitlines()]
        self.assertEqual(len(rows), 3)
        self.assertEqual([row["ordinal"] for row in rows], [1, 2, 3])
        self.assertEqual([row["verdict"] for row in rows], ["failed", "error", "ready"])
        self.assertIn("holes", rows[0]["failed_checks"])
        self.assertEqual(rows[1]["failed_checks"], [])
        self.assertEqual(rows[1]["unknown_checks"], [])
        self.assertEqual(rows[2]["failed_checks"], [])
        self.assertEqual(rows[2]["unknown_checks"], [])

        # Keep full paths and raw exception details out of stdout and stderr.
        combined = proc.stdout + proc.stderr
        for secret in (str(self.root), str(offset), str(malformed), str(nominal)):
            self.assertNotIn(secret, combined)

        # All source bytes remain unchanged.
        for path, content in before.items():
            self.assertEqual(path.read_bytes(), content)

    def test_all_ready_batch_exits_zero(self):
        _, nominal = self._make_plates()
        copy_nominal = self.root / "nominal_copy.stl"
        copy_nominal.write_bytes(nominal.read_bytes())
        before = nominal.read_bytes()

        proc = self._run(self.contract, nominal, copy_nominal)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        rows = [json.loads(line) for line in proc.stdout.splitlines()]
        self.assertEqual([row["ordinal"] for row in rows], [1, 2])
        self.assertEqual([row["verdict"] for row in rows], ["ready", "ready"])
        self.assertEqual(nominal.read_bytes(), before)
        self.assertEqual(copy_nominal.read_bytes(), before)

    def test_preserves_needs_review_verdict_and_exits_nonzero(self):
        import importlib.util

        spec = importlib.util.spec_from_file_location("check_revisions", self.script)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)

        fake_reply = {
            "status": "needs_review",
            "failed_checks": [],
            "unknown_checks": ["self_intersection"],
        }
        with patch.object(module, "mesh_check", return_value=fake_reply):
            rows = module.check_revisions({"require_closed": True}, ["part.stl"])
            code = module.main(["--contract", str(self.contract), "part.stl"])
        self.assertEqual(code, 1)
        self.assertEqual(
            rows,
            [
                {
                    "ordinal": 1,
                    "verdict": "needs_review",
                    "failed_checks": [],
                    "unknown_checks": ["self_intersection"],
                }
            ],
        )

    def test_unreadable_contract_rejected_before_checking_files(self):
        import importlib.util

        missing = self.root / "missing.json"
        bad_json = self.root / "bad.json"
        bad_json.write_text("{not valid json", encoding="utf-8")
        not_object = self.root / "list.json"
        not_object.write_text("[1, 2, 3]", encoding="utf-8")

        spec = importlib.util.spec_from_file_location("check_revisions", self.script)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)

        for contract_path in (missing, bad_json, not_object):
            with self.subTest(contract=contract_path.name):
                with patch.object(module, "mesh_check") as mock_check:
                    code = module.main(["--contract", str(contract_path), "a.stl", "b.stl"])
                self.assertEqual(code, 2)
                mock_check.assert_not_called()
                proc = self._run(contract_path, self.root / "a.stl")
                self.assertEqual(proc.returncode, 2)
                self.assertEqual(proc.stdout, "")
                self.assertNotIn(str(self.root), proc.stderr)
