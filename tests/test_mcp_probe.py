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
                    "nominal_spacing": 40.0,
                },
            )

    def test_auto_core_and_full_repair_in_isolation(self):
        for mode in ("auto", "core", "full"):
            with self.subTest(mode=mode), TemporaryDirectory() as root:
                directory = Path(root)
                project = directory / "project"
                project.mkdir()
                original = project / "duplicate.stl"
                original.write_bytes(b"client-owned file")
                args = ["-m", "agentic_mesh", "mcp"]
                if mode != "full":
                    args.extend([f"--{mode}", f"--project-dir={project}"])
                args.extend(["--workspace", str(directory / "sessions")])
                result = probe(sys.executable, args, mode=mode)
                if mode == "auto":
                    self.assertEqual(
                        result["tools"], ["mesh_auto_repair", "mesh_check"]
                    )
                elif mode == "core":
                    self.assertEqual(
                        result["tools"],
                        [
                            "mesh_auto_repair",
                            "mesh_check",
                            "mesh_compare",
                            "mesh_deliver",
                            "mesh_fix",
                        ],
                    )
                else:
                    self.assertIn("mesh_auto_repair", result["tools"])
                    self.assertIn("mesh_session_open", result["tools"])
                    self.assertNotIn("mesh_build_from_code", result["tools"])
                self.assertIs(result["export_verified"], True)
                self.assertEqual(result["measured_spacing"], 40.5)
                self.assertEqual(result["nominal_spacing"], 40.0)
                self.assertEqual(original.read_bytes(), b"client-owned file")
                self.assertEqual(list(project.iterdir()), [original])
                self.assertEqual(list(directory.iterdir()), [project])

    def test_rejects_a_false_positive_for_the_nominal_plate(self):
        run = subprocess.run

        def tamper(*pos, **kw):
            process = run(*pos, **kw)
            replies = [json.loads(line) for line in process.stdout.splitlines()]
            replies[3]["result"]["structuredContent"]["status"] = "failed"
            process.stdout = "\n".join(map(json.dumps, replies))
            return process

        with patch("agentic_mesh.probe.subprocess.run", side_effect=tamper):
            with self.assertRaisesRegex(ValueError, "40.0"):
                probe(sys.executable, ["-m", "agentic_mesh", "mcp", "--cad"])

    def test_independent_readback_catches_a_substituted_stl(self):
        run = subprocess.run

        def tamper(*pos, **kw):
            process = run(*pos, **kw)
            replies = [json.loads(line) for line in process.stdout.splitlines()]
            content = replies[4]["result"]["structuredContent"]
            self.assertIs(content["export_verified"], True)
            source = Path(kw["cwd"]) / "test project" / "duplicate.stl"
            Path(content["output_path"]).write_bytes(source.read_bytes())
            return process

        with patch("agentic_mesh.probe.subprocess.run", side_effect=tamper):
            with self.assertRaisesRegex(ValueError, "readback"):
                probe(
                    sys.executable, ["-m", "agentic_mesh", "mcp", "--auto"], mode="auto"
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
