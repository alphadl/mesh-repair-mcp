"""Exercise opt-in local crossing repair and the boundary between review and approval."""
from contextlib import redirect_stdout
from io import StringIO
import importlib.util
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np

from agentic_mesh.glb_demo import textured_sample
from agentic_mesh.interfaces import StdioSession
from agentic_mesh.workspace import Workspace
from mesh_repair_advanced.glb import main, run_glb
from mesh_repair_advanced.glb_io import parse, encode
from mesh_repair_advanced.glb_untangle import fidelity

HAVE_EXTRA = all(importlib.util.find_spec(name) for name in ("scipy", "igl", "threadpoolctl"))


class UntangleTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.input = self.root / "crossing.glb"
        self.raw = textured_sample(crossing=True)
        self.input.write_bytes(self.raw)

    def pair(self, name="out", **kwargs):
        result = run_glb(self.input, self.root / name, geometry_copy=True, untangle=True, **kwargs)
        self.assertEqual(self.input.read_bytes(), self.raw)
        self.assertEqual(json.loads(Path(result["report_json"]).read_text(encoding="utf-8")), result)
        return result["geometry_copy"]

    def test_opt_in_only(self):
        for args in (dict(untangle=True), dict(geometry_copy=True, untangle="false"),
                     dict(untangle=True, geometry_copy=True, repair=True)):
            with self.assertRaises(ValueError):
                run_glb(self.input, **args)
        legacy = run_glb(self.input, geometry_copy=True)["geometry_copy"]
        self.assertNotIn("untangle", legacy)
        self.assertEqual(legacy["blockers"], ["self_intersections_fail"])
        self.assertIsNone(legacy["geometry_path"])
        self.assertEqual(legacy["verification"]["self_intersections"]["violation_count"], 3)

    def test_no_optional_dependency_needed_for_clean_seams(self):
        self.raw = textured_sample(seam=True)
        self.input.write_bytes(self.raw)
        with patch.dict("sys.modules", {"igl": None, "scipy": None}):
            pair = self.pair()
        self.assertEqual(pair["status"], "ready")
        self.assertEqual(pair["untangle"]["status"], "not_needed")
        self.assertTrue(pair["render"]["attributes_equal"])

    def test_missing_extra_is_actionable_and_atomic(self):
        with patch.dict("sys.modules", {"igl.copyleft.cgal": None}):
            with self.assertRaisesRegex(ValueError, r"mesh-repair-mcp\[untangle\]"):
                self.pair()
        self.assertEqual(list((self.root / "out").iterdir()), [])
        self.assertEqual(self.input.read_bytes(), self.raw)

    def test_transform_refusal(self):
        a = parse(self.raw)
        a.header["nodes"][0]["scale"] = [2, 1, 1]
        self.raw = encode(a.header, bytes(a.binary))
        self.input.write_bytes(self.raw)
        pair = self.pair()
        self.assertIn("transformed_surface", pair["blockers"])
        self.assertIsNone(pair["geometry_path"])

    def test_measure_incident_faces_and_ignore_unused_triangles(self):
        original = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [2, 0, 0], [0, 2, 0]], float)
        changed = original.copy()
        changed[0, 2] = .01
        metrics = fidelity(original, changed, np.array([[0, 1, 2], [1, 3, 4]]))
        self.assertFalse(metrics["passes"])
        self.assertEqual(metrics["over_limit_examples"], [0])
        self.assertEqual(metrics["changed_triangles"], 1)

    @unittest.skipUnless(HAVE_EXTRA, "optional untangle extra")
    def test_roundtrip_and_source_independent_recheck(self):
        pair = self.pair(lang="zh")
        self.assertEqual(pair["status"], "ready")
        self.assertEqual(pair["untangle"]["before_pairs"], 3)
        self.assertTrue(pair["untangle"]["cgal_clear"])
        self.assertTrue(pair["untangle"]["metrics"]["passes"])
        self.assertFalse(pair["render"]["attributes_equal"])
        self.assertTrue(pair["render"]["non_position_attributes_equal"])
        original, adjusted = parse(self.raw), parse(Path(pair["render_path"]).read_bytes())
        np.testing.assert_array_equal(original.parts[0].faces, adjusted.parts[0].faces)
        np.testing.assert_array_equal(original.parts[0].attrs["TEXCOORD_0"],
                                      adjusted.parts[0].attrs["TEXCOORD_0"])
        self.assertEqual(original.binary, adjusted.binary[:len(original.binary)])
        self.assertEqual(original.header["materials"], adjusted.header["materials"])
        self.assertEqual(original.header["images"], adjusted.header["images"])
        points = adjusted.parts[0].vertices
        np.testing.assert_array_equal(points[0], points[4])
        self.assertFalse(np.array_equal(original.parts[0].vertices, points))
        self.assertEqual(run_glb(pair["geometry_path"], strict=True)["delivery_status"], "ready")
        html = (self.root / "out/report.html").read_text(encoding="utf-8")
        self.assertIn("局部自交修复", html)
        self.assertNotIn("最大角点位移为零", html)

    @unittest.skipUnless(HAVE_EXTRA, "optional untangle extra")
    def test_review_only_cannot_leak_approved_paths(self):
        def excessive(x, *_):
            x[x[:, 2].argmax(), 2] += .01
            x[np.abs(x[:, 2] - .0004) < 1e-6, 2] = -.0004
            return x

        with patch("mesh_repair_advanced.untangle_solver.solve", excessive):
            pair = self.pair()
            self.assertEqual(pair["status"], "needs_review")
            self.assertEqual(pair["verification"]["status"], "ready")
            self.assertIn("fidelity_limit_exceeded", pair["blockers"])
            for key in ("geometry", "render"):
                self.assertIsNone(pair[key + "_path"])
                self.assertFalse((self.root / "out" / (key + ".glb")).exists())
                self.assertTrue(Path(pair["review_" + key + "_path"]).is_file())
            self.assertIn("Review only", (self.root / "out/report.html").read_text(encoding="utf-8"))
            with redirect_stdout(StringIO()):
                self.assertEqual(main([str(self.input), "--geometry-copy", "--untangle", "--json"]), 1)

    @unittest.skipUnless(HAVE_EXTRA, "optional untangle extra")
    def test_failed_proposals_and_recheck_are_withheld(self):
        for ix, proposal in enumerate([None, np.zeros((8, 3)), np.ones((8, 3)) * np.nan]):
            with patch("mesh_repair_advanced.untangle_solver.solve", return_value=proposal):
                pair = self.pair(str(ix))
                self.assertEqual(pair["untangle"]["status"], "failed")
                self.assertFalse(list((self.root / str(ix)).glob("*.glb")))
        def untouched_crossing(x, *_):
            return x + .0001
        with patch("mesh_repair_advanced.untangle_solver.solve", untouched_crossing):
            pair = self.pair()
            self.assertIn("cgal_remaining_intersection", pair["blockers"])
            self.assertFalse(list((self.root / "out").glob("*.glb")))

    @unittest.skipUnless(HAVE_EXTRA, "optional untangle extra")
    def test_public_mcp_and_cli_agree(self):
        output = StringIO()
        with redirect_stdout(output):
            self.assertEqual(main([str(self.input), "--geometry-copy", "--untangle", "--json"]), 0)
        pair = json.loads(output.getvalue())["geometry_copy"]
        session = StdioSession(Workspace(self.root / "ws"), project_dir=self.root, glb=True)
        def call(method, params):
            return session.handle(dict(jsonrpc="2.0", id=1, method=method, params=params))["result"]
        call("initialize", dict(protocolVersion="2025-06-18", capabilities={},
                                clientInfo=dict(name="untangle", version="1")))
        session.handle(dict(jsonrpc="2.0", method="notifications/initialized"))
        schema = call("tools/list", {})["tools"][0]["inputSchema"]
        self.assertFalse(schema["properties"]["untangle"]["default"])
        reply = call("tools/call", dict(name="mesh_glb_audit", arguments=dict(
            input_path="crossing.glb", out_dir="result", geometry_copy=True, untangle=True)))
        self.assertFalse(reply["isError"], reply)
        got = reply["structuredContent"]["geometry_copy"]
        self.assertEqual(got["geometry_sha256"], pair["geometry_sha256"])
        self.assertEqual(got["render_sha256"], pair["render_sha256"])
