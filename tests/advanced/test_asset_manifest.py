"""Local manifest evidence, synthetic geometry and public CLI regressions."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import numpy as np

from mesh_repair_advanced.asset_manifest import evaluate_manifest


class ManifestTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.asset = self.folder / "tetra.npz"
        np.savez(
            self.asset,
            vertices=[[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]],
            faces=[[0, 2, 1], [0, 1, 3], [1, 2, 3], [2, 0, 3]],
        )
        self.digest = hashlib.sha256(self.asset.read_bytes()).hexdigest()
        self.source = {
            "path": self.asset.name,
            "source": "generated fixture",
            "sha256": self.digest,
        }
        self.manifest = self.folder / "cases.json"

    def write_manifest(self, cases):
        self.manifest.write_text(json.dumps({"schema_version": 1, "cases": cases}))

    def test_independent_verdicts_and_provenance(self):
        shifted = self.folder / "shifted.npz"
        with np.load(self.asset) as source:
            np.savez(shifted, vertices=source["vertices"] + 1e-9, faces=source["faces"])
        shifted_source = {"path": shifted.name, "source": "translated fixture"}
        self.write_manifest(
            [
                {
                    "id": "closed",
                    **self.source,
                    "constraints": {"require_closed": True},
                },
                {
                    "id": "wrong-count",
                    **self.source,
                    "constraints": {"expected_components": 2},
                },
                {
                    "id": "sampled",
                    **self.source,
                    "reference": shifted_source,
                    "constraints": {"max_surface_distance": 0},
                    "budget": {"surface_samples": 6},
                },
                {
                    "id": "exact",
                    **self.source,
                    "reference": self.source,
                    "constraints": {"max_surface_distance": 0},
                },
                {"id": "wrong-asset", **self.source, "sha256": "0" * 64},
                {
                    "id": "wrong-reference",
                    **self.source,
                    "reference": self.source | {"sha256": "1" * 64},
                },
            ]
        )
        report = evaluate_manifest(self.manifest)
        self.assertEqual(
            report["counts"], {"pass": 2, "fail": 1, "unknown": 1, "error": 2}
        )
        closed, failed, sampled, exact, mismatch, reference_mismatch = report["cases"]
        self.assertEqual(closed["inspection"]["boundary_edges"], 0)
        self.assertEqual(
            closed["asset"]["geometry_fingerprint"],
            closed["verification"]["fingerprint"],
        )
        self.assertEqual(closed["asset"]["sha256"], self.digest)
        self.assertEqual(closed["asset"]["source"], "generated fixture")
        self.assertGreater(closed["elapsed_seconds"], 0)
        self.assertEqual(failed["verification"]["checks"]["components"]["actual"], 1)
        self.assertEqual(sampled["verification"]["options"]["surface_samples"], 6)
        self.assertTrue(
            sampled["verification"]["checks"]["surface_distance"]["sampled_pass"]
        )
        self.assertTrue(exact["verification"]["checks"]["surface_distance"]["exact_pass"])
        self.assertEqual(mismatch["asset"]["expected_sha256"], "0" * 64)
        self.assertEqual(mismatch["asset"]["sha256"], self.digest)
        self.assertNotIn("verification", mismatch)
        self.assertEqual(reference_mismatch["reference"]["sha256"], self.digest)
        self.assertNotIn("verification", reference_mismatch)

    def test_bad_request_and_missing_asset_do_not_abort_later_cases(self):
        self.write_manifest(
            [
                {"id": "typo", **self.source, "constraints": {"require_close": True}},
                {"id": "bad-budget", **self.source, "budget": {"max_tests": 0}},
                {"id": "missing", **self.source, "path": "does-not-exist.npz"},
                {"id": "closed", **self.source},
            ]
        )
        report = evaluate_manifest(self.manifest)
        self.assertEqual(
            [row["status"] for row in report["cases"]],
            ["error", "error", "error", "pass"],
        )

    def test_cli_publishes_a_new_report_and_preserves_inputs(self):
        self.write_manifest([{"id": "tetra", **self.source}])
        output = self.folder / "out.json"
        cmd = [
            sys.executable,
            "-m",
            "agentic_mesh",
            "advanced",
            "evaluate-manifest",
            str(self.manifest),
            "--output",
            str(output),
        ]
        run = subprocess.run(cmd, text=True, capture_output=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        before = output.read_bytes()
        self.assertEqual(json.loads(before)["counts"]["pass"], 1)
        self.assertEqual(subprocess.run(cmd, capture_output=True).returncode, 2)
        self.assertEqual(before, output.read_bytes())
        self.assertEqual(
            hashlib.sha256(self.asset.read_bytes()).hexdigest(), self.digest
        )

    def test_duplicate_case_ids_are_invalid(self):
        self.write_manifest([{"id": "x", **self.source}] * 2)
        with self.assertRaisesRegex(ValueError, "Duplicate case id"):
            evaluate_manifest(self.manifest)
