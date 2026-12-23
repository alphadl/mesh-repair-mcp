"""Actual subprocess lifetimes, deadline propagation and recoverable live IDs."""

from __future__ import annotations

import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from mesh_repair_advanced.mcp_server import _isolated_dispatch, _kill_process
from mesh_repair_advanced.runtime import BlenderRunner, LiveBlenderClient
from mesh_repair_advanced.runtime.deadline import DEADLINE_ENV


@unittest.skipUnless(os.name == "posix", "POSIX process group regressions")
class ProcessDeadlineTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.executable = self.folder / "fixture-blender"
        self.marker = self.folder / "started"

    def executable_script(self, source):
        self.executable.write_text("#!/usr/bin/env python3\n" + source)
        self.executable.chmod(0o700)

    @staticmethod
    def alive(pid):
        state = subprocess.run(
            ["ps", "-o", "stat=", "-p", str(pid)],
            capture_output=True,
            text=True,
            check=False,
        ).stdout.strip()
        return bool(state) and not state.startswith("Z")

    def test_timeout_cleanup_reaps_an_already_exited_worker(self):
        with subprocess.Popen(
            [sys.executable, "-c", "pass"], start_new_session=True
        ) as worker:
            # Observe exit without wait() or poll(), which would reap the worker.
            deadline = time.monotonic() + 10
            while self.alive(worker.pid):
                self.assertLess(
                    time.monotonic(), deadline, "fixture worker did not exit"
                )
            _kill_process(worker)
            self.assertEqual(worker.returncode, 0)

    def test_server_timeout_stops_worker_and_nested_grandchild(self):
        self.executable_script(
            "import json,os,pathlib,signal,subprocess,sys,time\n"
            "signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
            "child=subprocess.Popen([sys.executable,'-c','import time; time.sleep(60)'])\n"
            f"pathlib.Path({str(self.marker)!r}).write_text(json.dumps([os.getpid(),child.pid,"
            f"os.getpgid(0),os.getppid(),float(os.environ[{DEADLINE_ENV!r}])]))\n"
            "time.sleep(60)\n"
        )
        started = time.monotonic()
        reply = _isolated_dispatch(
            {
                "name": "blender_scene_info",
                "arguments": {"blend_path": str(self.folder / "unused.blend")},
            },
            workspace_root=self.folder / "ws",
            blender_executable=self.executable,
            allow_code_execution=False,
            timeout=2,
        )
        self.assertFalse(reply["ok"])
        self.assertEqual(reply["error"]["code"], "timeout", reply)
        self.assertFalse(reply["error"]["retryable"])
        self.assertIn("inspect", reply["error"]["next_step"])
        pid, grandchild, group, supervisor, deadline = json.loads(
            self.marker.read_text()
        )
        try:
            self.assertEqual(group, supervisor)
            self.assertAlmostEqual(deadline, started + 2, delta=0.1)
            wait_until = time.monotonic() + 2
            while (
                any(self.alive(p) for p in (pid, grandchild, supervisor))
                and time.monotonic() < wait_until
            ):
                time.sleep(0.025)
            self.assertFalse(any(self.alive(p) for p in (pid, grandchild, supervisor)))
        finally:
            for process_id in (pid, grandchild):
                if self.alive(process_id):
                    os.kill(process_id, signal.SIGKILL)

    def test_runner_reuses_one_deadline_for_multiple_blender_calls(self):
        self.executable_script(
            "import os,pathlib,sys,time\n"
            f"marker=pathlib.Path({str(self.marker)!r})\n"
            f"with marker.open('a') as f: f.write(os.environ[{DEADLINE_ENV!r}]+'\\n')\n"
            "time.sleep(0.03)\n"
            'pathlib.Path(sys.argv[-1]).write_text(\'{"ok":true,"result":{}}\')\n'
        )
        deadline = time.monotonic() + 5
        runner = BlenderRunner(self.executable, timeout=90)
        with patch.dict(os.environ, {DEADLINE_ENV: str(deadline)}):
            self.assertTrue(runner.call("scene_info")["ok"])
            self.assertTrue(runner.call("scene_info")["ok"])
        self.assertEqual(
            [float(line) for line in self.marker.read_text().splitlines()],
            [deadline] * 2,
        )
        with patch.dict(os.environ, {DEADLINE_ENV: str(time.monotonic() - 1)}):
            self.assertEqual(runner.call("scene_info")["error"]["code"], "timeout")
        self.assertEqual(len(self.marker.read_text().splitlines()), 2)

    def test_inflight_live_request_returns_usable_id_on_outer_timeout(self):
        live = self.folder / "live"
        for subdir in ("inbox", "processing", "outbox"):
            (live / subdir).mkdir(parents=True)
        (live / "bridge.json").write_text(
            json.dumps({"token": "fixture", "status": "running"})
        )
        claimed = []
        stop = threading.Event()

        def claim_request():
            while not stop.is_set():
                for path in (live / "inbox").glob("*.json"):
                    path.rename(live / "processing" / path.name)
                    claimed.append(path.stem)
                    return
                stop.wait(0.01)

        bridge = threading.Thread(target=claim_request, daemon=True)
        bridge.start()
        try:
            reply = _isolated_dispatch(
                {"name": "blender_scene_info", "arguments": {"live": True}},
                workspace_root=self.folder / "ws",
                blender_executable=None,
                allow_code_execution=False,
                timeout=2,
                live_directory=live,
            )
        finally:
            stop.set()
            bridge.join()
        self.assertFalse(reply["ok"])
        error = reply["error"]
        self.assertEqual(error["code"], "live_timeout", reply)
        self.assertFalse(error["retryable"])
        self.assertIn("blender_live_result", error["next_step"])
        details = error.get("details", error)
        self.assertEqual(details["outcome"], "indeterminate")
        self.assertEqual([details["request_id"]], claimed)
        request_id = claimed[0]
        (live / "outbox" / (request_id + ".json")).write_text(
            json.dumps({"ok": True, "result": {"done": True}})
        )
        self.assertTrue(LiveBlenderClient(live).result(request_id)["result"]["done"])
