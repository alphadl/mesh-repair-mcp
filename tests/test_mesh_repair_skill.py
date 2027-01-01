"""Exercise the optional skill against the same local engine used by the CLI."""
from contextlib import redirect_stdout, redirect_stderr
from copy import deepcopy
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
from agentic_mesh.glb_demo import textured_sample
from mesh_repair_advanced.auto_repair import auto_repair
from mesh_repair_advanced.glb import run_glb
from mesh_repair_advanced.glb_io import encode, parse

SKILL = Path(__file__).resolve().parents[1] / "skills/mesh-repair"
spec = importlib.util.spec_from_file_location("runner", SKILL / "scripts/repair.py")
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


class SkillTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.src = self.root / "Secret Client.npz"
        np.savez(self.src, vertices=[[0,0,0],[1,0,0],[0,1,0],[0,0,1]],
                 faces=[[0,2,1],[0,1,3],[0,3,2],[1,2,3],[0,2,1]])

    def test_review_copy_does_not_clear_delivery(self):
        self.assertIn("name: mesh-repair", (SKILL / "SKILL.md").read_text(encoding="utf-8"))
        src = self.root / "example.glb"
        src.write_bytes(textured_sample())
        report = run_glb(src, review=True)
        self.assertEqual(report["status"], "repaired")
        self.assertEqual(runner.summary(report)[0], "needs_review")
        with self.assertRaises(ValueError):
            runner.summary(dict(report, delivery_status="ready"))

    def test_source_and_strict_index_cleanup_stay_distinct(self):
        src = self.root / "source.glb"
        src.write_bytes(textured_sample())
        repaired = auto_repair(src)
        self.assertEqual(runner.summary(repaired)[:3], ("ready", "GLB / strict geometry", "Copy rechecked"))
        with self.assertRaises(ValueError):
            runner.summary(dict(repaired, export_verified=False))
        for fresh in (auto_repair(repaired["output_path"]), run_glb(repaired["output_path"], strict=True)):
            self.assertEqual(runner.summary(fresh)[:3], ("ready", "GLB / strict geometry", "Source only"))
            with self.assertRaises(ValueError):
                runner.summary(dict(fresh, verification=repaired["verification"]))

    def test_standalone_pair_and_auto_pair_have_independent_verdicts(self):
        src = self.root / "a.glb"
        src.write_bytes(textured_sample(seam=True))
        for report in (run_glb(src, geometry_copy=True), auto_repair(src, geometry_copy=True)):
            self.assertEqual(report["delivery_status"], "needs_review")
            status, _, outcome, right, rows, notes = runner.summary(report)
            self.assertEqual((status, outcome, right), ("ready", "Pair rechecked", "Geometry copy"))
            self.assertIn(("Boundary edges", 4, 0), rows)
            self.assertIn("original needs review", notes[0])
        src.write_bytes(textured_sample(crossing=True))
        for report in (run_glb(src, geometry_copy=True), auto_repair(src, geometry_copy=True)):
            self.assertIsNotNone(report["geometry_copy"]["readback"])
            status, _, outcome, right, rows, _ = runner.summary(report)
            self.assertEqual((status, outcome, right), ("failed", "Pair withheld", "Input only"))
            self.assertTrue(all(row[2] is None for row in rows))

    def test_reject_missing_or_contradictory_pair_evidence(self):
        src = self.root / "a.glb"
        src.write_bytes(textured_sample(seam=True))
        report = auto_repair(src, geometry_copy=True)
        for field, value in (
            ("export_verified", False), ("output_path", None), ("render_sha256", "0" * 64),
            ("status", "needs_review"), ("geometry_copy", None),
            ("geometry_copy.render.texture_bytes_equal", False),
            ("geometry_copy.verification.self_intersections.search_complete", False),
            ("geometry_copy.verification.vertex_links.status", "unknown"),
            ("geometry_copy.verification.sha256", "0" * 64),
            ("geometry_copy.readback.indexed", {}), ("geometry_copy.blockers", ["withheld"]),
            ("geometry_copy.review_render_path", "unexpected"),
            ("geometry_copy.untangle", {"status": "needs_review"}),
            ("delivery_status", "<script>private</script>"),
        ):
            with self.subTest(field), self.assertRaises(ValueError):
                copy = deepcopy(report)
                obj = copy
                *parents, key = field.split(".")
                for parent in parents:
                    obj = obj[parent]
                obj[key] = value
                runner.summary(copy)

    def test_image_mismatch_overrides_geometry_ready(self):
        src = self.root / "a.glb"
        asset = parse(textured_sample(seam=True))
        asset.header["images"][0]["mimeType"] = "image/jpeg"
        src.write_bytes(encode(asset.header, bytes(asset.binary)))
        for report in (run_glb(src, geometry_copy=True), auto_repair(src, geometry_copy=True)):
            self.assertEqual(report["geometry_copy"]["status"], "ready")
            self.assertEqual(runner.summary(report)[0], "needs_review")

    @unittest.skipUnless(all(importlib.util.find_spec(p) for p in ("igl", "scipy", "threadpoolctl")),
                         "optional crossing solver")
    def test_fidelity_can_still_withhold_a_valid_geometry_pair(self):
        src = self.root / "a.glb"
        src.write_bytes(textured_sample(crossing=True))
        report = auto_repair(src, untangle=True)
        self.assertEqual(runner.summary(report)[0], "ready")
        report["geometry_copy"]["untangle"]["metrics"]["passes"] = False
        with self.assertRaises(ValueError):
            runner.summary(report)

        def excessive(x, *_):
            x[x[:, 2].argmax(), 2] += .01
            x[abs(x[:, 2] - .0004) < 1e-6, 2] = -.0004
            return x

        with patch("mesh_repair_advanced.untangle_solver.solve", excessive):
            review = auto_repair(src, untangle=True)
        self.assertEqual(review["geometry_copy"]["verification"]["status"], "ready")
        status, _, _, right, _, _ = runner.summary(review)
        self.assertEqual((status, right), ("needs_review", "Input only"))

    @unittest.skipUnless(importlib.util.find_spec("PIL"), "optional card renderer")
    def test_from_report_matches_auto_cli_and_opens_no_assets(self):
        for name, options, code, verdict in (("seam", {"seam": True}, 0, "ready"),
                                             ("cross", {"crossing": True}, 1, "failed"),
                                             ("duplicate", {}, 3, "needs_review")):
            with self.subTest(name), redirect_stdout(io.StringIO()):
                src = self.root / ("Secret Client " + name + ".glb")
                src.write_bytes(textured_sample(**options))
                out = self.root / name
                self.assertEqual(runner.cli(["auto", str(src), "--geometry-copy", "--out-dir", str(out)]), code)
                report = out / "report.json"
                data = json.loads(report.read_bytes())
                self.assertEqual(data["status"], verdict)
                # Imported JSON is a record. Assets may be inaccessible or no longer present.
                src.unlink()
                for path in out.glob("*.glb"):
                    path.unlink()
                with patch.object(runner, "previews", side_effect=AssertionError("opened preview")):
                    self.assertEqual(runner.main(["--from-report", str(report)]), code)
                md = (out / "share/mesh-check.md").read_text(encoding="utf-8")
                self.assertTrue(md.startswith(f"**Mesh Repair MCP | {verdict}**"))
                self.assertIn("| Boundary edges | 4 | 0 |" if code == 0 else "Pair withheld", md)
                for path in (out / "share").iterdir():
                    content = path.read_bytes()
                    self.assertNotIn(b"Secret Client", content)
                    self.assertNotIn(str(self.root).encode(), content)
                    self.assertNotIn(data["source_sha256"].encode(), content)

    @unittest.skipUnless(importlib.util.find_spec("PIL"), "optional card renderer")
    def test_fresh_pair_card_and_incompatible_modes(self):
        src = self.root / "a.glb"
        src.write_bytes(textured_sample(seam=True))
        out = self.root / "fresh"
        with redirect_stdout(io.StringIO()):
            self.assertEqual(runner.main([str(src), "--geometry-copy", "--out-dir", str(out)]), 0)
        self.assertIn("Pair rechecked", (out / "share/index.html").read_text(encoding="utf-8"))
        self.assertEqual(src.read_bytes(), textured_sample(seam=True))
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            runner.main(["--from-report", str(out / "report.json"), "--geometry-copy"])

    @unittest.skipUnless(importlib.util.find_spec("PIL"), "optional card renderer")
    def test_exports_and_gates(self):
        from PIL import Image
        for key, code, contract in (("pass", 0, {}), ("fail", 1, {"expected_dimensions": [2,1,1]}),
                                    ("check", 3, {"max_tests": 1})):
            with self.subTest(key), redirect_stdout(io.StringIO()):
                out = self.root / key
                rules = self.root / "drawing.json"
                rules.write_text(json.dumps(contract))
                original = self.src.read_bytes()
                args = [str(self.src), "--out-dir", str(out), "--contract", str(rules)]
                self.assertEqual(runner.main(args), code)
                self.assertEqual(original, self.src.read_bytes())
                record = json.loads((out / "report.json").read_text())
                self.assertEqual(bool(record["output_path"]), code == 0)
                folder = out / "share"
                self.assertEqual(len(list(folder.iterdir())), 4)
                for path in folder.iterdir():
                    self.assertNotIn(b"Secret Client", path.read_bytes())
                    self.assertNotIn(str(self.root).encode(), path.read_bytes())
                with Image.open(folder / "mesh-check.gif") as image:
                    self.assertEqual(image.n_frames, 2)
                with Image.open(folder / "mesh-check.png") as image:
                    self.assertEqual(image.size, (1200, 630))
                self.assertIn(record["status"], (folder / "mesh-check.md").read_text(encoding="utf-8"))
                with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                    runner.main(args)
