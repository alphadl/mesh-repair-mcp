"""An explicit split-seam operation must keep render and geometry evidence distinct."""

from contextlib import redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

from agentic_mesh.glb_demo import textured_sample
from agentic_mesh.interfaces import StdioSession
from agentic_mesh.workspace import Workspace
from mesh_repair_advanced.glb import main, run_glb
from mesh_repair_advanced.glb_io import encode, parse

if __package__:
    from .test_glb import fixture, TETRA, POINTS
else:
    from test_glb import fixture, TETRA, POINTS


def soup(offsets, *, explain=True, reverse=False):
    # Each face has independent render IDs. UVs can account for every split.
    corners = np.array([np.asarray(POINTS)[TETRA] + shift for shift in offsets])
    xyz = corners.reshape(-1, 3)
    uv = np.zeros((len(xyz), 2))
    if explain:
        uv[:, 0] = np.arange(len(xyz)) / len(xyz)
    faces = np.arange(len(xyz)).reshape(-1, 3)
    if reverse:
        faces[0] = faces[0, ::-1]
    h, b, _ = fixture(xyz, faces, uv)
    h["meshes"][0]["primitives"][0]["attributes"].pop("NORMAL")
    return h, b


class GeometryCopyTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.source = self.root / "part.glb"
        self.raw = textured_sample(seam=True)
        self.source.write_bytes(self.raw)

    def copy(self, raw, **options):
        self.source.write_bytes(raw)
        report = run_glb(self.source, geometry_copy=True, **options)
        self.assertEqual(self.source.read_bytes(), raw)
        self.assertIsNone(report["candidate"])
        self.assertFalse(report["review_eligible"])
        self.assertNotEqual(report["delivery_status"], "ready")
        self.assertEqual(json.loads(Path(report["report_json"]).read_text(encoding="utf-8")), report)
        return report["geometry_copy"]

    def test_source_stays_split_and_reopened_geometry_passes_independent_strict(self):
        copy = self.copy(self.raw, lang="zh")
        self.assertEqual(copy["status"], "ready")
        self.assertEqual(copy["seams"]["checked_pairs"], 2)
        self.assertEqual(copy["seams"]["uv_split"], 2)
        self.assertEqual(copy["seams"]["merged_vertices"], 1)
        geometry, render = Path(copy["geometry_path"]), Path(copy["render_path"])
        self.assertEqual(copy["geometry_sha256"], copy["verification"]["sha256"])
        self.assertIn("几何副本 · ready", geometry.with_name("report.html").read_text(encoding="utf-8"))
        clean = run_glb(geometry, strict=True)
        self.assertEqual(clean["delivery_status"], "ready")
        self.assertEqual(clean["indexed"]["boundary"], 0)
        self.assertEqual(clean["source_sha256"], copy["geometry_sha256"])
        self.assertEqual(clean["attributes"]["images"], 0)
        checked = run_glb(render, strict=True)
        self.assertNotEqual(checked["delivery_status"], "ready")
        self.assertEqual(checked["indexed"]["boundary"], 4)
        self.assertEqual(checked["manifold_mappings"][0]["metrics"]["boundary"], 0)
        self.assertEqual(checked["source_sha256"], copy["render_sha256"])
        original, reloaded = parse(self.raw), parse(render.read_bytes())
        self.assertEqual(reloaded.binary[:len(original.binary)], original.binary)
        self.assertEqual(original.header["images"], reloaded.header["images"])
        np.testing.assert_array_equal(original.parts[0].faces, reloaded.parts[0].faces)
        for name, arr in original.parts[0].attrs.items():
            np.testing.assert_array_equal(arr, reloaded.parts[0].attrs[name])

    def test_world_positions_survive_hierarchy_and_nonuniform_scale(self):
        h, b = soup([(0, 0, 0)])
        h["nodes"][0].update(scale=[2.1, 3, .9])
        h["nodes"].append(dict(translation=[4.1, 5.2, 6], children=[0]))
        h["scenes"][0]["nodes"] = [1]
        raw = encode(h, bytes(b))
        result = self.copy(raw)
        self.assertEqual(result["status"], "ready")
        a, b = parse(raw).parts[0], parse(Path(result["geometry_path"]).read_bytes()).parts[0]
        np.testing.assert_array_equal(a.vertices[a.faces], b.vertices[b.faces])

    def test_unexplained_split_true_hole_and_touching_shells_withheld(self):
        for offsets, options, expected in [
            ([(0, 0, 0)], {"explain": False}, "unclassified_seam"),
            ([(0, 0, 0)], {"reverse": True}, "positions_winding"),
            ([(0, 0, 0), (1, 0, 0)], {}, "grouped_vertex_defect"),
            ([(0, 0, 0), (.1, .1, .1)], {}, "self_intersections_fail"),
        ]:
            with self.subTest(blocker=expected):
                h, b = soup(offsets, **options)
                blocked = self.copy(encode(h, bytes(b)))
                self.assertIn(expected, blocked["blockers"])
                self.assertIsNone(blocked["geometry_path"])
                self.assertIsNone(blocked["render_path"])
        h, b = soup([(0, 0, 0)])
        h["accessors"][3]["count"] -= 3
        blocked = self.copy(encode(h, bytes(b)))
        self.assertIn("unpaired_boundary", blocked["blockers"])

    def test_full_scan_catches_unexplained_pairs_outside_the_sample(self):
        h, b = soup([(2 * i, 0, 0) for i in range(200)])
        # The last tetra has identical UVs on both sides of its six edges.
        for idx in range(2388, 2400):
            b[32 * idx + 12:32 * idx + 20] = bytes(8)
        copy = self.copy(encode(h, bytes(b)))
        self.assertEqual(copy["seams"]["checked_pairs"], 1200)
        self.assertEqual(copy["seams"]["unclassified"], 6)
        self.assertIsNone(copy["geometry_path"])

    def test_unsupported_scope_incomplete_links_and_inconclusive_search(self):
        h, b = soup([(0, 0, 0)])
        for material in ("MASK", "BLEND"):
            h["materials"][0]["alphaMode"] = material
            self.assertIn("alpha_material", self.copy(encode(h, bytes(b)))["blockers"])
        with patch("mesh_repair_advanced.glb_audit._MAX_LINK_FACES", 1):
            copy = self.copy(self.raw)
            self.assertIn("indexed_vertex_links_incomplete", copy["blockers"])
            self.assertIsNone(copy["geometry_path"])
        from mesh_repair_advanced.glb import triangle_intersections

        def limited(*args, **kwargs):
            kwargs["max_broadphase_tests"] = 1
            return triangle_intersections(*args, **kwargs)

        with patch("mesh_repair_advanced.glb.triangle_intersections", limited):
            copy = self.copy(self.raw)
            self.assertEqual(copy["status"], "needs_review")
            self.assertIn("self_intersections_unknown", copy["blockers"])
            self.assertIsNone(copy["geometry_path"])

    def test_no_implicit_edits_or_conflicting_requests(self):
        report = run_glb(self.source)
        self.assertNotIn("geometry_copy", report)
        for flags in ({"geometry_copy": 1}, {"fix_image_types": True},
                      {"geometry_copy": True, "fix_image_types": "yes"},
                      *({"geometry_copy": True, option: True} for option in ("repair", "review", "strict"))):
            with self.assertRaises(ValueError):
                run_glb(self.source, **flags)
        self.assertEqual(list(self.root.rglob("*.glb")), [self.source])

    def test_rollback_on_publication_collision_and_report_error(self):
        link = os.link

        def collide(source, target):
            if target.name == "geometry.glb":
                target.write_bytes(b"concurrent")
            link(source, target)

        out = self.root / "out"
        with patch("mesh_repair_advanced.glb_geometry.os.link", collide):
            with self.assertRaises(FileExistsError):
                run_glb(self.source, out, geometry_copy=True)
        self.assertFalse((out / "render.glb").exists())
        self.assertEqual((out / "geometry.glb").read_bytes(), b"concurrent")
        with patch("mesh_repair_advanced.glb.render", side_effect=ValueError("report")):
            with self.assertRaisesRegex(ValueError, "report"):
                run_glb(self.source, self.root / "extra", geometry_copy=True)
        self.assertFalse(list((self.root / "extra").iterdir()))
        self.assertEqual(self.source.read_bytes(), self.raw)

    def test_cli_and_mcp_dispatch(self):
        with redirect_stdout(StringIO()) as stdout:
            code = main([str(self.source), "--geometry-copy", "--json"])
        self.assertEqual(code, 0)
        pair = json.loads(stdout.getvalue())["geometry_copy"]
        server = StdioSession(Workspace(self.root / "ws"), project_dir=self.root, glb=True)
        def request(method, params):
            return server.handle({"jsonrpc": "2.0", "id": 1, "method": method, "params": params})
        request("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                               "clientInfo": {"name": "copy-test", "version": "1"}})
        server.handle({"jsonrpc": "2.0", "method": "notifications/initialized"})
        reply = request("tools/call", {"name": "mesh_glb_audit", "arguments": {
            "input_path": "part.glb", "out_dir": "result", "geometry_copy": True,
        }})["result"]
        self.assertFalse(reply["isError"], reply)
        checked = reply["structuredContent"]
        self.assertIn("geometry_copy.geometry_path", checked["next_step"])
        self.assertNotIn("review_option", checked)
        self.assertEqual(checked["geometry_copy"]["geometry_sha256"], pair["geometry_sha256"])
        self.assertNotIn("pairs", checked["geometry_copy"]["verification"]["self_intersections"])
