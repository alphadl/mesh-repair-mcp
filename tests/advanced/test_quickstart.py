"""Exercise the documented first run, including handoff to the persistent tool API."""

from __future__ import annotations

from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np

from mesh_repair_advanced.io import load_mesh
from mesh_repair_advanced.agent_tools import dispatch_agent_tool
from mesh_repair_advanced.__main__ import main


class QuickstartTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def invoke(self, *args):
        output = StringIO()
        with redirect_stdout(output):
            code = main([*map(str, args), "--json"])
        return code, json.loads(output.getvalue())

    def test_demo_export_and_inspection_share_one_session(self):
        code, report = self.invoke("demo", "--out-dir", self.root / "demo")
        self.assertEqual(code, 0, report)
        self.assertEqual(report["status"], "needs_review")
        self.assertEqual(
            report["actions"],
            [
                {"operation": "clean", "status": "accepted", "reasons": []},
                {"operation": "orient", "status": "accepted", "reasons": []},
            ],
        )
        self.assertEqual(report["before"]["duplicate_faces"], 1)
        self.assertEqual(report["after"]["duplicate_faces"], 0)
        self.assertEqual(report["after"]["unused_vertices"], 0)
        self.assertGreater(report["after"]["signed_volume"], 0)
        self.assertIs(report["after"]["self_intersection"], False)
        self.assertTrue(report["after"]["self_intersection_verified"])
        self.assertEqual(json.loads(Path(report["report"]).read_text()), report)
        trace = json.loads(Path(report["trajectory"]).read_text())
        self.assertEqual(trace["stop_reason"], "request_review")

        response = dispatch_agent_tool(
            {
                "name": "mesh_session_inspect",
                "arguments": {"session_id": report["session_id"]},
            },
            workspace_root=report["workspace"],
        )
        self.assertTrue(response["ok"], response)
        self.assertEqual(response["result"]["diagnostics"], report["after"])
        self.assertEqual(response["result"]["status"], report["status"])
        self.assertEqual(response["result"]["review_reasons"], report["review_reasons"])
        self.assertEqual(
            response["result"]["fingerprint"],
            load_mesh(report["candidate"]).fingerprint(),
        )

    def test_existing_directory_is_preserved(self):
        sentinel = self.root / "input.npz"
        sentinel.write_bytes(b"existing file")
        code, _ = self.invoke("demo", "--out-dir", self.root)
        self.assertNotEqual(code, 0)
        self.assertEqual(sentinel.read_bytes(), b"existing file")
        self.assertEqual(list(self.root.iterdir()), [sentinel])

    def test_attribute_loss_and_candidate_export_are_separate_choices(self):
        source = self.root / "colored.npz"
        np.savez(
            source,
            vertices=[[0, 0, 0], [1, 0, 0], [0, 1, 0]],
            faces=[[0, 1, 2]],
            rgb=[[0, 1, 0]],
        )
        original_bytes = source.read_bytes()
        code, problem = self.invoke("run", source, "--out-dir", self.root / "refused")
        self.assertNotEqual(code, 0)
        self.assertIn("additional channels", problem["error"]["message"])
        code, report = self.invoke(
            "run", source, "--geometry-only", "--out-dir", self.root / "review"
        )
        self.assertEqual(code, 0, report)
        self.assertIsNone(report["candidate"])
        self.assertEqual(report["status"], "needs_review")
        self.assertEqual(report["after"]["boundary_edges"], 3)
        self.assertEqual(source.read_bytes(), original_bytes)
        self.assertFalse((self.root / "review" / "candidate.npz").exists())
        code, exported = self.invoke(
            "run",
            source,
            "--geometry-only",
            "--save-candidate",
            "--out-dir",
            self.root / "export",
        )
        self.assertEqual(code, 0, exported)
        self.assertTrue(Path(exported["candidate"]).is_file())
        self.assertEqual(source.read_bytes(), original_bytes)
