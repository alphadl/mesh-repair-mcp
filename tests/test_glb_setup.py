"""Public entry points for the textured offline example."""

import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest

from agentic_mesh.interfaces import main
from agentic_mesh.glb_demo import textured_sample


class GlbEntryTests(unittest.TestCase):
    def invoke(self, expected, *args):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            status = main(list(map(str, args)))
        self.assertEqual(status, expected, output.getvalue())
        return json.loads(output.getvalue())

    def test_compact_catalog_and_launcher(self):
        tools = self.invoke(0, "tools", "--glb")
        self.assertEqual([item["name"] for item in tools], ["mesh_glb_audit"])
        self.assertIn("strict", tools[0]["inputSchema"]["properties"])
        config = self.invoke(0, "mcp-config", "--glb", "--launcher", "python")
        args = config["mcpServers"]["mesh-repair-mcp"]["args"]
        self.assertIn("--glb", args)
        self.assertNotIn("--auto", args)
        self.assertEqual(Path(args[args.index("--project-dir") + 1]), Path.cwd())

    def test_demo_and_automatic_routing(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "sample"
            args = ("glb-demo", "--out", root, "--lang", "zh", "--json")
            info = self.invoke(0, *args)
            self.assertEqual(info["status"], "ready")
            self.assertEqual(info["glb_status"], "repaired")
            self.assertTrue(info["candidate"]["readback"]["embedded_images_equal"])
            self.assertTrue((root / "review" / "report.html").is_file())
            self.invoke(2, *args)
            source = root / "textured.glb"
            self.assertEqual(source.read_bytes(), textured_sample())
            self.assertIsNone(self.invoke(1, "auto", source, "--inspect-only",
                                          "--out-dir", root / "inspection", "--json")["candidate"])
            upper = root / "copy.GLB"
            upper.write_bytes(source.read_bytes())
            for flag in ("--contract", "--requirements", "--expect-plan-id", "--profile", "--plan"):
                err = self.invoke(2, "auto", upper, flag, "solid", "--json")
                self.assertIn("GLB", err["error"])
            repaired = self.invoke(0, "auto", upper, "--json")
            self.assertEqual(repaired["delivery_status"], "ready")
            self.assertEqual(upper.read_bytes(), textured_sample())
            reopened = self.invoke(0, "auto", repaired["candidate"]["path"], "--inspect-only", "--json")
            self.assertEqual(reopened["glb_status"], "pass")
            self.assertIsNone(reopened["candidate"])
