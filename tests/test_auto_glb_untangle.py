"""Static GLB handoff through the existing Auto tool and CLI."""
from contextlib import redirect_stdout
from hashlib import sha256
import importlib.util
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from agentic_mesh.glb_demo import textured_sample
from agentic_mesh.interfaces import StdioSession, main
from agentic_mesh.workspace import Workspace
from mesh_repair_advanced.auto_repair import auto_repair
from mesh_repair_advanced.glb import run_glb

EXTRA = all(importlib.util.find_spec(p) for p in ("igl", "scipy", "threadpoolctl"))


class GLBAutoTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.source = self.root / "part.GLB"
        self.raw = textured_sample(crossing=True)
        self.source.write_bytes(self.raw)

    def cli(self, code, *flags):
        output = StringIO()
        with redirect_stdout(output):
            rc = main(["auto", str(self.source), "--json", *flags])
        self.assertEqual(rc, code, output.getvalue())
        return json.loads(output.getvalue())

    def mcp(self, server_mode, **kwargs):
        mode = server_mode
        compact = mode != "full"
        options = {mode: True, "project_dir": self.root} if compact else {}
        s = StdioSession(Workspace(self.root / ("ws-" + mode)), **options)

        def call(method, **params):
            return s.handle(dict(jsonrpc="2.0", id=1, method=method, params=params))["result"]

        init = call("initialize", protocolVersion="2025-06-18", capabilities={},
                    clientInfo=dict(name="glb-auto", version="1"))
        self.assertIn("untangle=true", init["instructions"])
        s.handle(dict(jsonrpc="2.0", method="notifications/initialized"))
        tools = {t["name"]: t for t in call("tools/list")["tools"]}
        props = tools["mesh_auto_repair"]["inputSchema"]["properties"]
        for k in ("untangle", "geometry_copy", "fix_image_types"):
            self.assertIs(props[k]["default"], False)
        args = dict(input_path=self.source.name if compact else str(self.source), **kwargs)
        result = call("tools/call", name="mesh_auto_repair", arguments=args)
        self.assertFalse(result["isError"], result)
        data = result["structuredContent"]
        self.assertEqual(json.loads(result["content"][0]["text"]), data)
        return data

    def withheld(self, data):
        self.assertFalse(data["export_verified"])
        for key in ("output_path", "output_sha256", "render_path", "render_sha256"):
            self.assertIsNone(data[key])
        self.assertNotEqual(data["status"], "ready")

    def test_no_unrequested_copy_or_position_edits(self):
        for item in (self.mcp("auto", mode="inspect"), self.cli(3)):
            self.withheld(item)
            self.assertNotIn("geometry_copy", item)
            self.assertFalse(list(Path(item["report_path"]).parent.glob("*.glb")))
        self.assertEqual(self.source.read_bytes(), self.raw)
        data = self.mcp("core", geometry_copy=True)
        self.withheld(data)
        self.assertEqual(data["details"], ["self_intersections_fail"])

    def test_reject_unsupported_contracts_before_writing(self):
        for args in (dict(reference_path=self.source), dict(acceptance={}), dict(plan={}),
                     dict(profile="surface"), dict(untangle=1), dict(geometry_copy="yes"),
                     dict(fix_image_types=True), dict(untangle=True, mode="inspect"),
                     dict(geometry_copy=True, mode="inspect"), dict(requirements="a plate")):
            with self.subTest(args=args), self.assertRaises(ValueError):
                auto_repair(self.source, **args)
        with self.assertRaisesRegex(ValueError, "GLB"):
            auto_repair(self.root / "part.obj", untangle=True)
        self.cli(2, "--untangle", "--inspect-only")
        self.assertEqual(list(self.root.iterdir()), [self.source])

    def test_image_type_mismatch_blocks_pair_handoff(self):
        # A valid, but incorrect declaration. Rebuild the aligned JSON chunk.
        from mesh_repair_advanced.glb_io import encode, parse
        asset = parse(textured_sample(seam=True))
        asset.header["images"][0]["mimeType"] = "image/jpeg"
        self.source.write_bytes(encode(asset.header, bytes(asset.binary)))
        data = self.mcp("auto", untangle=True)
        self.withheld(data)
        self.assertEqual(data["details"], ["image_mime_mismatch"])
        self.assertIn("--fix-image-types", Path(data["report_path"]).read_text(encoding="utf-8"))

    def test_strict_cleanup_and_noop(self):
        self.source.write_bytes(textured_sample())
        result = self.mcp("full")
        self.assertTrue(result["export_verified"])
        self.assertEqual(result["output_path"], result["candidate"]["path"])
        fresh = auto_repair(result["output_path"])
        self.assertEqual((fresh["status"], fresh["reason"]), ("ready", "already_ready"))
        self.assertIsNone(fresh["output_path"])
        self.assertFalse(fresh["export_verified"])

    def test_checked_seam_does_not_need_solver(self):
        self.source.write_bytes(textured_sample(seam=True))
        with patch.dict("sys.modules", {"igl": None, "scipy": None}):
            data = self.cli(0, "--untangle")
        self.assertEqual(data["operations"], ["geometry_copy"])
        self.assertEqual(data["geometry_copy"]["untangle"]["status"], "not_needed")
        self.assertEqual(data, json.loads(Path(data["json_path"]).read_bytes()))

    @skipUnless(EXTRA, "optional untangle extra")
    def test_excessive_motion_is_review_only(self):
        def excessive(x, *_):
            x[x[:, 2].argmax(), 2] += .01
            x[abs(x[:, 2] - .0004) < 1e-6, 2] = -.0004
            return x

        with patch("mesh_repair_advanced.untangle_solver.solve", excessive):
            data = self.cli(3, "--untangle", "--lang", "zh")
        self.withheld(data)
        self.assertEqual(data["details"], ["fidelity_limit_exceeded"])
        self.assertIn("请勿交付", Path(data["report_path"]).read_text(encoding="utf-8"))
        self.assertEqual({p.name for p in Path(data["report_path"]).parent.glob("*.glb")},
                         {"review-render.glb", "review-geometry.glb"})

    @skipUnless(EXTRA, "optional untangle extra")
    def test_auto_core_full_cli_match_the_independently_checked_pair(self):
        audit = run_glb(self.source, geometry_copy=True, untangle=True)["geometry_copy"]
        results = [self.mcp(mode, untangle=True, fix_image_types=True)
                   for mode in ("auto", "core", "full")]
        results.append(self.cli(0, "--untangle", "--fix-image-types"))
        for data in results:
            self.assertEqual(data["status"], "ready")
            self.assertTrue(data["export_verified"])
            self.assertNotEqual(data["delivery_status"], "ready")  # original
            self.assertEqual(data["operations"], ["geometry_copy", "untangle"])
            for name, key in (("geometry", "output"), ("render", "render")):
                path = Path(data[key + "_path"])
                self.assertEqual(path.name, name + ".glb")
                self.assertEqual(sha256(path.read_bytes()).hexdigest(), audit[name + "_sha256"])
                self.assertEqual(data[key + "_sha256"], audit[name + "_sha256"])
            record = json.loads(Path(data["json_path"]).read_bytes())
            self.assertEqual(record["status"], data["status"])
            self.assertIn("Auto · ready", Path(data["report_path"]).read_text(encoding="utf-8"))
        self.assertEqual(self.source.read_bytes(), self.raw)
