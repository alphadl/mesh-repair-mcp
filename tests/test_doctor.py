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
