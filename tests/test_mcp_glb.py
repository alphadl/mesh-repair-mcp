"""Exercise the installed full MCP tool, compact profiles and CLI on one input."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from agentic_mesh.interfaces import tool_catalog
from benchmarks.agent_delivery.cases import textured
from benchmarks.tool_selection.recovery import StdioClient


class GLBClientTests(unittest.TestCase):
    def test_catalog_and_cli(self):
        name = "mesh_glb_audit"
        full = {tool["name"]: tool for tool in tool_catalog()}
        self.assertEqual(full[name]["inputSchema"]["required"], ["input_path", "out_dir"])
        self.assertFalse(full[name]["annotations"]["destructiveHint"])
        self.assertFalse(full[name]["inputSchema"]["properties"]["strict"]["default"])
        for profile in ["auto", "core", "cad"]:
            self.assertNotIn(name, [t["name"] for t in tool_catalog(**{profile: True})])
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "fixture.glb"
            source.write_bytes(textured())
            proc = subprocess.run(
                [sys.executable, "-I", "-m", "mesh_repair", "glb", str(source),
                 "--lang", "zh", "--json"], check=True, capture_output=True, timeout=30,
            )
            report = json.loads(proc.stdout)
            self.assertEqual(report["status"], "pass")
            self.assertEqual(report["positions"]["nonmanifold_vertices"], 0)
            self.assertIn('lang="zh"', Path(report["report_html"]).read_text(encoding="utf-8"))
            self.assertIsNone(report["candidate"])

    def test_worker_and_copy(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            source = root / "open.glb"
            data = textured((0, 2, 1))
            source.write_bytes(data)
            with StdioClient(root, mode="full") as client:
                options = dict(input_path=str(source), out_dir=str(root / "inspect"))
                def audit(**kwargs):
                    return client.call("mesh_glb_audit", **(options | kwargs))

                inspected = audit()
                self.assertFalse(inspected["error"], inspected)
                self.assertEqual(inspected["result"]["status"], "failed")
                self.assertIsNone(inspected["result"]["candidate"])
                self.assertEqual(inspected["result"]["indexed"]["nonmanifold_vertices"], 3)
                self.assertEqual(inspected["result"]["introduced_nonmanifold_vertices"], 0)
                self.assertTrue(audit(repair=True)["error"])
                self.assertTrue(audit(out_dir="relative")["error"])
                self.assertTrue(audit(input_path="https://example.org/asset.glb")["error"])
                self.assertTrue(audit(out_dir=str(root / "unsafe"), repair=1)["error"])
                self.assertFalse((root / "unsafe").exists())
                repair = audit(out_dir=str(root / "copy"), repair=True)
                self.assertFalse(repair["error"], repair)
                self.assertIn("self_intersections", repair["result"]["not_checked"])
                delta = repair["result"]["vertex_changes"]["copy"]["indexed"]
                self.assertEqual(3, delta["resolved_defects"])
                self.assertEqual(0, delta["introduced_defects"])
                self.assertNotIn("examples", delta)
                candidate = repair["result"]["candidate"]
                self.assertTrue(candidate["review_required"])
                self.assertTrue(candidate["readback"]["all_vertex_attributes_equal"])
                self.assertTrue(Path(candidate["path"]).is_file())
                self.assertEqual(repair["result"]["delivery_status"], "needs_review")
                self.assertTrue(audit(out_dir=str(root / "invalid"), strict=1)["error"])
                strict = audit(out_dir=str(root / "strict"), strict=True, repair=True)
                self.assertFalse(strict["error"], strict)
                result = strict["result"]
                self.assertEqual(result["delivery_status"], "ready")
                self.assertEqual(result["verification"]["target"], "candidate")
                self.assertEqual(result["verification"]["self_intersections"]["status"], "pass")
                self.assertNotIn("pairs", result["verification"]["self_intersections"])
                self.assertEqual(source.read_bytes(), data)
