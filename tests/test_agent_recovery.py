"""Recovery instructions must be executable without weakening delivery gates."""

import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from mesh_repair_advanced.agent_tools import dispatch_agent_tool
from mesh_repair_advanced.cad import mesh_deliver, mesh_fix
from mesh_repair_advanced.errors import DeliveryReviewError
from mesh_repair_advanced.io import AssetIOError
from mesh_repair_advanced.workspace import WorkspaceManager


ROOT = Path(__file__).resolve().parents[1]


def module(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "benchmarks" / "tool_selection" / f"{name}.py")
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name) / "trial"
        self.recovery = module("recovery")
        self.inputs = self.recovery.prepare(self.root)

    def tool(self, name, **args):
        return dispatch_agent_tool({"name": name, "arguments": args}, workspace_root=self.root / "work")

    def test_real_core_stdio_refuses_review_without_unavailable_override(self):
        with self.recovery.StdioClient(self.root) as client:
            fixed = self.recovery._success(client.call("mesh_fix", input_path=str(self.root / "nominal.stl"),
                                           acceptance={"max_tests": 1}))
            self.assertEqual(fixed["status"], "needs_review")
            self.recovery._success(client.call("mesh_compare", session_ids=fixed["session_ids"]))
            error = self.recovery._error(self.recovery._deliver(client, fixed, "denied.stl"), "delivery_needs_review")
            self.assertFalse(error["retryable"])
            self.assertEqual(error["details"]["stage"], "candidate")
            self.assertTrue(error["details"]["review_reasons"])
            self.assertNotIn("accept_needs_review", json.dumps(error))
            self.recovery._error(self.recovery._deliver(client, fixed, "denied.stl", accept_needs_review=True), "invalid_arguments")
            self.assertIn("result", client.request("ping", {}))
        self.assertFalse((self.root / "denied.stl").exists())
        self.assertEqual(self.recovery.digest(self.root / "nominal.stl"), self.inputs["nominal.stl"])

    def test_exact_duplicate_is_no_longer_a_review_case(self):
        with self.recovery.StdioClient(self.root) as client:
            fixed = self.recovery._success(client.call("mesh_fix", input_path=str(self.root / "duplicate.stl")))
            self.assertEqual(fixed["status"], "ready")
            saved = self.recovery._success(self.recovery._deliver(client, fixed, "cleaned.stl"))
            self.assertEqual(saved["readback"]["status"], "ready")
        self.assertEqual(self.recovery.digest(self.root / "duplicate.stl"), self.inputs["duplicate.stl"])

    def test_readback_review_keeps_structured_reason_and_removes_temporary_output(self):
        manager = WorkspaceManager(self.root / "workspace")
        fixed = mesh_fix(manager, self.root / "rounding.npz", acceptance={"max_surface_distance": 0.01})
        self.assertEqual(fixed["status"], "ready")
        target = self.root / "rounded.stl"
        with self.assertRaises(DeliveryReviewError) as caught:
            mesh_deliver(manager, fixed["session_id"], target, expected_version=fixed["version"])
        self.assertEqual(caught.exception.code, "delivery_needs_review")
        self.assertIsInstance(caught.exception, AssetIOError)
        self.assertEqual(caught.exception.details["stage"], "readback")
        self.assertEqual(caught.exception.details["checks"]["surface_distance"], "unknown")
        self.assertNotIn("accept_needs_review", str(caught.exception))
        self.assertFalse(target.exists())
        self.assertFalse(list(self.root.glob(".mesh-repair-*")))

    def test_stale_version_recompare_then_output_collision(self):
        with self.recovery.StdioClient(self.root) as client:
            fixed = self.recovery._fix(client)
            error = self.recovery._error(self.recovery._deliver(client, fixed, "out.stl", expected_version=0), "stale_version")
            self.assertEqual(error["details"]["expected_version"], 0)
            self.assertEqual(error["details"]["current_version"], fixed["version"])
            self.assertEqual(set(error["details"]["session_ids"]), set(fixed["session_ids"]))
            comparison = self.recovery._success(client.call("mesh_compare", session_ids=error["details"]["session_ids"]))
            candidate = next(row for row in comparison["candidates"] if row["session_id"] == fixed["session_id"])
            self.assertEqual(candidate["delivery_status"], "ready")
            target = self.root / "out.stl"
            target.write_bytes(b"keep this existing file")
            self.recovery._error(self.recovery._deliver(client, fixed, target.name), "output_exists")
            self.assertEqual(target.read_bytes(), b"keep this existing file")
            output = self.recovery._success(self.recovery._deliver(client, fixed, "fresh.stl", expected_version=candidate["version"]))
            self.assertEqual(output["readback"]["status"], "ready")

    def test_validation_and_missing_inputs_have_stable_categories(self):
        for name, arguments, expected in [
            ("mesh_check", {"input_path": str(self.root / "absent.stl")}, "input_not_found"),
            ("mesh_check", {"input_path": str(self.root / "absent.obj")}, "input_not_found"),
            ("mesh_check", {"input_path": str(self.root / "nominal.stl"), "invented": True}, "invalid_arguments"),
            ("mesh_deliver", {"session_id": "0" * 32, "expected_version": 0,
                              "output_path": str(self.root / "unknown.stl")}, "unknown_session"),
        ]:
            with self.subTest(code=expected):
                result = self.tool(name, **arguments)
                self.assertFalse(result["ok"])
                self.assertEqual(result["error"]["code"], expected)
                self.assertFalse(result["error"]["retryable"])
                self.assertTrue(result["error"]["next_step"])

    def test_semantic_scorer_accepts_a_corrected_request_and_rejects_extra_mutation(self):
        source = self.root / "nominal.stl"
        report = self.tool("mesh_check", input_path=str(source))["result"]
        valid = {"name": "mesh_check", "arguments": {"input_path": str(source)},
                 "result": report, "error": False}
        failed = {"name": "mesh_check", "arguments": {"input_path": "missing.stl"},
                  "result": {"error": {"code": "input_not_found"}}, "error": True}
        scorer = module("score")
        self.assertTrue(scorer.semantic_outcome(self.root, "a", [failed, valid]))
        extra = {"name": "mesh_fix", "arguments": {}, "result": {}, "error": False}
        self.assertFalse(scorer.semantic_outcome(self.root, "a", [valid, extra]))

    def test_semantic_scorer_rejects_an_extra_successful_delivery(self):
        def call(name, **arguments):
            reply = self.tool(name, **arguments)
            self.assertTrue(reply["ok"], reply)
            return {"name": name, "arguments": arguments, "result": reply["result"], "error": False}

        fixed = call("mesh_fix", input_path=str(self.root / "flipped.stl"), acceptance={"expected_genus": 0})
        compared = call("mesh_compare", session_ids=fixed["result"]["session_ids"])
        args = {"session_id": fixed["result"]["session_id"], "expected_version": fixed["result"]["version"]}
        stray = call("mesh_deliver", **args, output_path=str(self.root / "extra" / "corrected.stl"))
        intended = call("mesh_deliver", **args, output_path=str(self.root / "corrected.stl"))
        scorer = module("score")
        self.assertTrue(scorer.semantic_outcome(self.root, "f", [fixed, compared, intended]))
        self.assertFalse(scorer.semantic_outcome(self.root, "f", [fixed, compared, stray, intended]))

    def test_semantic_scorer_accepts_a_symlinked_parent_but_not_a_different_file(self):
        alias = self.root.parent / "parent-alias"
        try:
            alias.symlink_to(self.root.parent.resolve(), target_is_directory=True)
        except OSError as exc:
            self.skipTest(f"Directory symlinks unavailable: {exc}")
        linked_root = alias / self.root.name

        def call(name, **arguments):
            reply = self.tool(name, **arguments)
            self.assertTrue(reply["ok"], reply)
            return {"name": name, "arguments": arguments, "result": reply["result"], "error": False}

        inspected = call("mesh_check", input_path=str(linked_root / "nominal.stl"))
        self.assertNotEqual(inspected["arguments"]["input_path"], inspected["result"]["input_path"])
        scorer = module("score")
        self.assertTrue(scorer.semantic_outcome(linked_root, "a", [inspected]))
        wrong = self.root / "other" / "nominal.stl"
        wrong.parent.mkdir()
        wrong.write_bytes((self.root / "nominal.stl").read_bytes())
        mismatched = inspected | {"arguments": {"input_path": str(wrong)}}
        self.assertFalse(scorer.semantic_outcome(linked_root, "a", [mismatched]))

        fixed = call("mesh_fix", input_path=str(linked_root / "flipped.stl"), acceptance={"expected_genus": 0})
        compared = call("mesh_compare", session_ids=fixed["result"]["session_ids"])
        delivered = call("mesh_deliver", session_id=fixed["result"]["session_id"],
                         expected_version=fixed["result"]["version"], output_path=str(linked_root / "corrected.stl"))
        self.assertTrue(scorer.semantic_outcome(linked_root, "f", [fixed, compared, delivered]))

    def test_scorer_reads_artifacts_from_a_relocated_trial(self):
        with self.recovery.StdioClient(self.root) as client:
            fixed = self.recovery._fix(client)
            self.recovery._success(client.call("mesh_compare", session_ids=fixed["session_ids"]))
            self.recovery._success(self.recovery._deliver(client, fixed, "corrected.stl"))
            trace = client.trace
        moved = self.root.with_name("moved-trial")
        self.root.rename(moved)
        self.assertFalse(self.root.exists())
        scorer = module("score")
        self.assertTrue(scorer.semantic_outcome(moved, "f", trace))
        (moved / "corrected.stl").rename(moved / "unexpected.stl")
        self.assertFalse(scorer.semantic_outcome(moved, "f", trace))

    def test_native_client_proxy_forwards_protocol_and_records_actual_calls(self):
        (self.root / "mode").write_text("core")
        (self.root / "active-task").write_text("a")
        messages = [
            {"id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "proxy-regression", "version": "1"}}},
            {"method": "notifications/initialized"},
            {"id": 2, "method": "tools/call", "params": {"name": "mesh_check", "arguments": {"input_path": str(self.root / "nominal.stl")}}},
            {"id": 3, "method": "ping", "params": {}},
        ]
        completed = subprocess.run(
            [sys.executable, str(ROOT / "benchmarks/tool_selection/client_proxy.py"), str(self.root)],
            input="".join(json.dumps({"jsonrpc": "2.0", **row}) + "\n" for row in messages),
            text=True, encoding="utf-8", capture_output=True, check=True, timeout=30,
        )
        replies = [json.loads(line) for line in completed.stdout.splitlines()]
        self.assertEqual([r["id"] for r in replies], [1, 2, 3])
        self.assertEqual(replies[1]["result"]["structuredContent"]["status"], "ready")
        logged = [json.loads(line) for line in (self.root / "calls.jsonl").read_text().splitlines()]
        self.assertEqual(len(logged), 1)
        self.assertEqual(logged[0]["task"], "a")
        self.assertFalse(logged[0]["error"])
        self.assertGreaterEqual(logged[0]["elapsed_seconds"], 0)


if __name__ == "__main__":
    unittest.main()
