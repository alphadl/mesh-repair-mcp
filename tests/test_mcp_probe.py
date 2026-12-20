"""Check a real stdio launch without touching a configured workspace."""

import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import agentic_mesh
from agentic_mesh.probe import probe


class ProbeTests(unittest.TestCase):
    def setUp(self):
        src = str(Path(agentic_mesh.__file__).resolve().parents[1])
        env = patch.dict(os.environ, PYTHONPATH=src)
        env.start()
        self.addCleanup(env.stop)

    def test_real_process_reports_shifted_bore_and_preserves_workspace(self):
        with TemporaryDirectory() as root:
            project = Path(root) / "CAD 零件"
            project.mkdir()
            workspace = project / "user data"
            args = [
                "-m",
                "agentic_mesh",
                "mcp",
                "--cad",
                "--project-dir",
                str(project),
                "--workspace",
                str(workspace),
            ]
            result = probe(sys.executable, args)
            self.assertEqual(list(project.iterdir()), [])
            self.assertEqual(args[-1], str(workspace))
            self.assertEqual(
                result,
                {
                    "server": "mesh-repair-mcp",
                    "version": agentic_mesh.__version__,
                    "tools": ["mesh_check", "mesh_compare", "mesh_deliver", "mesh_fix"],
                    "measured_spacing": 40.5,
                },
            )

    def test_launch_failures_are_actionable(self):
        with TemporaryDirectory() as root:
            with self.assertRaisesRegex(ValueError, "launch"):
                probe(str(Path(root) / "missing"), [])
        with self.assertRaisesRegex(ValueError, "timed out"):
            probe(sys.executable, ["-c", "import time; time.sleep(10)"], timeout=0.1)
        with self.assertRaisesRegex(ValueError, "exited"):
            probe(sys.executable, ["-c", "raise SystemExit(2)"])
        with self.assertRaisesRegex(ValueError, "response"):
            probe(sys.executable, ["-c", "print('missing JSON')"])

    def test_rejects_wrong_measurement(self):
        # A successful exit is insufficient if the response has incorrect geometry.
        run = subprocess.run

        def tamper(*pos, **kw):
            process = run(*pos, **kw)
            replies = [json.loads(line) for line in process.stdout.splitlines()]
            report = replies[2]["result"]["structuredContent"]
            report["checks"]["holes"]["measured_spacing"] = 40.0
            process.stdout = "\n".join(map(json.dumps, replies))
            return process

        with TemporaryDirectory() as root:
            args = ["-m", "agentic_mesh", "mcp", "--cad", f"--workspace={root}"]
            with patch(
                "agentic_mesh.probe.subprocess.run", side_effect=tamper
            ) as launch:
                with self.assertRaisesRegex(ValueError, "40.5"):
                    probe(sys.executable, args)
            self.assertFalse(Path(launch.call_args.kwargs["cwd"]).exists())
            self.assertEqual(list(Path(root).iterdir()), [])

    def test_rejects_full_server(self):
        with self.assertRaisesRegex(ValueError, "tools"):
            probe(sys.executable, ["-m", "agentic_mesh", "mcp"])
