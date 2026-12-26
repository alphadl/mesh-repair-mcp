"""Review cleanup stays opt-in, executable and separate from strict delivery."""

import json
from pathlib import Path
import tempfile
import unittest

from agentic_mesh.interfaces import StdioSession, tool_catalog
from agentic_mesh.workspace import Workspace
from benchmarks.agent_delivery.cases import textured


class GLBReviewInterfaceTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.asset = self.root / "textured part.glb"
        self.source = textured((2, 1, 0))
        self.asset.write_bytes(self.source)

    def start(self, **mode):
        self.client = StdioSession(
            Workspace(self.root / "workspace"), project_dir=self.root, **mode
        )
        response = self.client.handle({
            "id": 1, "jsonrpc": "2.0", "method": "initialize",
            "params": {
                "protocolVersion": "2025-06-18", "capabilities": {},
                "clientInfo": {"name": "test", "version": "1"},
            },
        })
        self.client.handle({"jsonrpc": "2.0", "method": "notifications/initialized"})
        return response["result"].get("instructions", "")

    def call(self, arguments, *, error=False):
        reply = self.client.handle({
            "id": 2, "jsonrpc": "2.0", "method": "tools/call",
            "params": {"name": "mesh_glb_audit", "arguments": arguments},
        })["result"]
        self.assertEqual(reply["isError"], error, reply)
        report = reply["structuredContent"]
        self.assertEqual(json.loads(reply["content"][0]["text"]), report)
        return report

    def test_discovery_and_profiles(self):
        for mode in ({}, {"glb": True}):
            with self.subTest(mode=mode):
                guide = self.start(**mode)
                self.assertIn("mesh_glb_audit", guide)
                self.assertIn("review=true", guide)
                self.assertIn("delivery_status=ready", guide)
                if mode:
                    self.assertNotIn("mesh_check", guide)
                item = next(t for t in tool_catalog(**mode) if t["name"] == "mesh_glb_audit")
                review = item["inputSchema"]["properties"]["review"]
                self.assertEqual(review["type"], "boolean")
                self.assertIs(review["default"], False)
                self.assertIn("review=true", item["description"])
        for mode in ("auto", "cad", "core"):
            self.assertNotIn("mesh_glb_audit", self.start(**{mode: True}))

    def test_option_replays_against_original_in_a_fresh_directory(self):
        self.start(glb=True)
        audit = self.call(dict(input_path=self.asset.name, out_dir="audit", lang="zh"))
        self.assertIsNone(audit["candidate"])
        option = audit["review_option"]
        self.assertEqual(option["name"], "mesh_glb_audit")
        args = option["arguments"]
        self.assertEqual(args["input_path"], str(self.asset))
        self.assertEqual(args["lang"], "zh")
        self.assertIs(args["review"], True)
        self.assertFalse(Path(args["out_dir"]).exists())
        review = self.call(args)
        self.assertNotIn("review_option", review)
        self.assertTrue(review["review"])
        self.assertEqual(review["delivery_status"], "needs_review")
        copy = review["candidate"]
        self.assertEqual(copy["removed_duplicates"], 1)
        self.assertEqual(copy["residual_risks"], [])
        self.assertTrue(copy["readback"]["index_order_verified"])
        self.assertTrue(Path(copy["path"]).is_file())
        self.assertEqual(json.loads(Path(review["report_json"]).read_bytes())["candidate"], copy)
        self.call(args, error=True)  # prior evidence has exclusive use of its directory
        self.assertEqual(self.asset.read_bytes(), self.source)

    def test_strict_never_downgrades_and_invalid_flags_do_not_create_files(self):
        self.start()
        args = dict(input_path=str(self.asset), out_dir=str(self.root / "strict"))
        for flags in (dict(strict=True, review=True), dict(review="true"), dict(review=1)):
            self.call(args | flags, error=True)
            self.assertFalse(Path(args["out_dir"]).exists())
        strict = self.call(args | dict(strict=True))
        self.assertNotIn("review_option", strict)
        self.assertNotEqual(strict["delivery_status"], "ready")
        self.asset.write_bytes(textured())
        clean = self.call(args | dict(out_dir=str(self.root / "clean")))
        self.assertNotIn("review_option", clean)
        self.assertIsNone(clean["candidate"])
