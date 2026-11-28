"""Executable README cases and Blender file-level acceptance checks."""

import hashlib
import os
from pathlib import Path
import shutil
import tempfile
import unittest

from agentic_mesh.blender import export_object, import_object
from agentic_mesh.io import load_mesh
from agentic_mesh.workflow import demo
from agentic_mesh.workspace import Workspace

import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "examples"))
from cases import nested_case, scene_case


class CaseTests(unittest.TestCase):
    def test_written_demo_is_current_session_geometry(self):
        with tempfile.TemporaryDirectory() as temp:
            report = demo(Path(temp) / "clean")
            self.assertEqual(
                (report["before"]["vertices"], report["before"]["triangles"]), (5, 5)
            )
            self.assertEqual(
                (report["current"]["vertices"], report["current"]["triangles"]), (4, 4)
            )
            self.assertEqual(report["current"]["inward_shells"], 0)
            self.assertEqual(report["version"], 2)
            self.assertEqual(report["digest"], load_mesh(report["output"]).digest)
            self.assertEqual(report["status"], "needs_review")

    def test_ambiguous_cavity_keeps_original(self):
        with tempfile.TemporaryDirectory() as temp:
            result = nested_case(Path(temp))
            self.assertTrue(result["unchanged"])
            self.assertEqual(result["version"], 0)

    @unittest.skipUnless(
        os.getenv("AGENTIC_MESH_BLENDER") or shutil.which("blender"),
        "requires Blender executable",
    )
    def test_new_scene_and_stale_source_refusal(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp) / "scene"
            case = scene_case(folder)
            self.assertEqual(case["saved_objects_verified"], 2)
            self.assertTrue(case["original_sha256_unchanged"])
            ws = Workspace(folder / "second-session")
            source = folder / "input.blend"
            state = import_object(ws, source, "Inspection part")
            with self.assertRaisesRegex(ValueError, "accept_review"):
                export_object(ws, state["session_id"], folder / "blocked.blend")
            # A byte change invalidates the receipt even if Blender could still open the file.
            with source.open("ab") as out:
                out.write(b"changed")
            with self.assertRaisesRegex(ValueError, "changed"):
                export_object(
                    ws,
                    state["session_id"],
                    folder / "blocked.blend",
                    accept_review=True,
                )
            self.assertFalse((folder / "blocked.blend").exists())
