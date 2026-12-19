"""Run the mounting plate example as a user would from a clean directory."""

import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

import numpy as np

from mesh_repair_advanced.asset_manifest import evaluate_manifest
from mesh_repair_advanced.io import load_mesh
from mesh_repair_advanced.workspace import WorkspaceManager


EXAMPLES = Path(__file__).resolve().parents[2] / "examples"


class PlateBenchmarkTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.output = self.root / "plate demo"

    def run_demo(self, *flags, via_cli=False):
        invocation = (
            ["-m", "agentic_mesh", "cad-demo"]
            if via_cli
            else [str(EXAMPLES / "cad_plate.py")]
        )
        return subprocess.run(
            [sys.executable, *invocation, "--out", str(self.output), *flags],
            cwd=self.root,
            text=True,
            capture_output=True,
        )

    def test_generate_only_writes_the_named_defects_and_never_overwrites(self):
        result = self.run_demo("--generate-only")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((self.output / "report.json").exists())
        self.assertEqual(
            (self.output / "plate.json").read_bytes(),
            (EXAMPLES / "cad" / "plate.json").read_bytes(),
        )
        for name, center_x, radius in [
            ("nominal", 20, 2.5),
            ("offset", 20.5, 2.5),
            ("undersized", 20, 2.0),
            ("missing", 20, None),
        ]:
            with self.subTest(name=name):
                vertices = load_mesh(self.output / f"{name}.stl").vertices
                np.testing.assert_allclose(np.ptp(vertices, axis=0), [60, 40, 6])
                # Only the rim (or center of the solid cap) lies in this region.
                points = vertices[np.linalg.norm(vertices[:, :2] - [20, 0], axis=1) < 5]
                distances = np.linalg.norm(points[:, :2] - [center_x, 0], axis=1)
                self.assertEqual(len(points), 2 if radius is None else 64)
                np.testing.assert_allclose(distances, radius or 0, atol=2e-6)
        path = self.output / "nominal.stl"
        path.write_bytes(b"existing user data")
        self.assertEqual(self.run_demo().returncode, 2)
        self.assertEqual(path.read_bytes(), b"existing user data")

    def test_real_verdicts_distinguish_dimensions_topology_and_hole_geometry(self):
        result = self.run_demo(via_cli=True)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        report = json.loads((self.output / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(report["counts"], {"ready": 1, "failed": 3})
        self.assertEqual(report["matched"], 4)
        cases = {case["file"]: case for case in report["cases"]}
        self.assertEqual(cases["nominal.stl"]["status"], "ready")
        self.assertEqual(cases["missing.stl"]["checks"]["genus"]["status"], "fail")
        for name in ("offset.stl", "undersized.stl"):
            checks = cases[name]["checks"]
            self.assertEqual(checks["genus"]["status"], "pass")
            self.assertEqual(checks["dimensions"]["status"], "pass")
            self.assertEqual(checks["self_intersections"]["status"], "pass")
            self.assertEqual(checks["holes"]["status"], "fail")
        offset = cases["offset.stl"]["checks"]["holes"]
        self.assertEqual(offset["spacing_status"], "fail")
        self.assertAlmostEqual(offset["measured_spacing"], 40.5, places=4)
        small = cases["undersized.stl"]["checks"]["holes"]
        self.assertEqual(small["spacing_status"], "pass")
        self.assertAlmostEqual(small["measurements"][1]["diameter"], 4, places=4)

    def test_same_drawing_applies_to_stl_readback_and_batch_verification(self):
        result = self.run_demo("--generate-only")
        self.assertEqual(result.returncode, 0, result.stderr)
        contract = json.loads((self.output / "plate.json").read_bytes())
        manager = WorkspaceManager(self.root / "workspace")
        opened = manager.open(
            str(self.output / "nominal.stl"),
            backend="numpy",
            profile="solid",
            acceptance=contract,
        )
        delivered = self.output / "delivered.stl"
        receipt = manager.export(opened["session_id"], delivered, expected_version=0)
        self.assertEqual(receipt["readback"]["status"], "ready")
        self.assertEqual(receipt["readback"]["checks"]["holes"], "pass")
        self.assertEqual(receipt["readback"]["checks"]["dimensions"], "pass")
        self.assertEqual(
            receipt["readback"]["fingerprint"], load_mesh(delivered).fingerprint()
        )

        cases = [
            {
                "id": name,
                "source": "mounting plate",
                "path": f"{name}.stl",
                "constraints": contract,
            }
            for name in ("delivered", "offset")
        ]
        manifest = self.output / "collection.json"
        manifest.write_text(
            json.dumps({"schema_version": 1, "cases": cases}), encoding="utf-8"
        )
        valid, offset = evaluate_manifest(manifest)["cases"]
        self.assertEqual(valid["status"], "pass", valid.get("error"))
        self.assertEqual(offset["status"], "fail", offset.get("error"))
        self.assertEqual(
            offset["verification"]["checks"]["holes"]["spacing_status"], "fail"
        )
