"""Check CLI diagnostics without relying on optional runtimes."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class DoctorTests(unittest.TestCase):
    def test_probe_and_invalid_explicit_path(self):
        with tempfile.TemporaryDirectory() as td:
            for missing in (False, True):
                command = [sys.executable, "-m", "agentic_mesh", "doctor", "--json"]
                if missing:
                    command += ["--blender", str(Path(td) / "no-such-blender")]
                env = os.environ.copy()
                env.pop("AGENTIC_MESH_BLENDER", None)
                reply = subprocess.run(
                    command, env=env, text=True, capture_output=True, timeout=25
                )
                self.assertEqual(reply.returncode, 2 if missing else 0, reply)
                data = json.loads(reply.stdout)
                self.assertEqual(data["ok"], not missing)
                self.assertEqual(data["stl_round_trip"], "ready")
                self.assertEqual(
                    set(data["cad_tools"]),
                    {"mesh_check", "mesh_fix", "mesh_compare", "mesh_deliver"},
                )
                self.assertEqual(bool(data["problems"]), missing)

    def test_non_blender_executable_rejected_for_flag_and_environment(self):
        for explicit in (False, True):
            command = [sys.executable, "-m", "agentic_mesh", "doctor", "--json"]
            env = os.environ.copy()
            env.pop("AGENTIC_MESH_BLENDER", None)
            if explicit:
                command += ["--blender", sys.executable]
            else:
                env["AGENTIC_MESH_BLENDER"] = sys.executable
            reply = subprocess.run(command, env=env, text=True, capture_output=True, timeout=30)
            data = json.loads(reply.stdout)
            self.assertEqual(reply.returncode, 2, reply)
            self.assertFalse(data["ok"])
            self.assertEqual(data["blender_status"], "failed")
            self.assertIsNone(data["blender_version"])
            self.assertEqual(data["stl_round_trip"], "ready")
            self.assertNotIn("worker_log", reply.stdout)

    def test_discovery_never_runs_an_unconfigured_worker(self):
        import contextlib
        import io
        from unittest.mock import patch
        from agentic_mesh.doctor import doctor

        out = io.StringIO()
        with patch.dict(os.environ, {}, clear=True), patch(
            "agentic_mesh.doctor.resolve_blender_executable", return_value=sys.executable
        ), patch("agentic_mesh.doctor.BlenderRunner") as runner, contextlib.redirect_stdout(out):
            self.assertEqual(doctor(as_json=True), 0)
            runner.assert_not_called()
        self.assertEqual(json.loads(out.getvalue())["blender_status"], "detected")
