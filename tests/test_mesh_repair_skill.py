"""Exercise the optional skill against the same local engine used by the CLI."""
from contextlib import redirect_stdout, redirect_stderr
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np
from agentic_mesh.glb_demo import textured_sample
from mesh_repair_advanced.glb import run_glb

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
