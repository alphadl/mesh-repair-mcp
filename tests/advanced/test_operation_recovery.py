"""Lost replies, interrupted writes and concurrent edit recovery."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

import numpy as np

from mesh_repair_advanced.agent_tools import dispatch_agent_tool
from mesh_repair_advanced.workspace import WorkspaceManager


class OperationRecoveryTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        asset = self.root / "tetra.npz"
        np.savez(
            asset,
            vertices=[[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]],
            faces=[[0, 2, 1], [0, 1, 3], [1, 2, 3], [2, 0, 3]],
        )
        self.manager = WorkspaceManager(self.root / "workspace")
        self.sid = self.manager.open(str(asset), backend="numpy")["session_id"]
        self.key = uuid4().hex

    def call(self, name, **arguments):
        return dispatch_agent_tool(
            {"name": name, "arguments": arguments}, self.manager.root
        )

    def test_original_reply_after_other_edits_and_restart(self):
        args = {
            "session_id": self.sid,
            "operation": "clean",
            "expected_version": 0,
            "operation_id": self.key,
        }
        first = self.call("mesh_apply", **args)
        self.assertTrue(first["ok"], first)
        self.manager.apply(self.sid, "orient", expected_version=1)
        self.assertEqual(self.call("mesh_apply", **args), first)
        status = self.call("mesh_operation_status", operation_id=self.key)["result"]
        self.assertEqual(status["status"], "completed")
        self.assertEqual(status["result"], first["result"])
        self.assertEqual(self.manager.inspect(self.sid)["steps_used"], 2)
        self.assertEqual(self.manager.inspect(self.sid)["version"], 2)

    def test_mismatched_payload_and_stale_request(self):
        args = {
            "session_id": self.sid,
            "operations": [{"operation": "orient"}],
            "expected_version": 0,
            "operation_id": self.key,
        }
        first = self.call("mesh_apply_batch", **args)
        self.assertTrue(first["ok"], first)
        self.assertEqual(self.call("mesh_apply_batch", **args), first)
        for changed in (
            {"operations": [{"operation": "clean"}]},
            {"expected_version": 1},
        ):
            reply = self.call("mesh_apply_batch", **(args | changed))
            self.assertFalse(reply["ok"])
            self.assertIn("different request", reply["error"]["message"])
        fresh = uuid4().hex
        stale = self.call("mesh_apply_batch", **(args | {"operation_id": fresh}))
        self.assertIn("version changed", stale["error"]["message"])
        self.assertEqual(self.manager.operation_status(fresh)["status"], "unknown")
        self.assertEqual(self.manager.inspect(self.sid)["steps_used"], 1)

    def test_interruption_after_staging_is_pending_and_never_replayed(self):
        with patch.object(
            self.manager, "_version", side_effect=RuntimeError("interrupted")
        ):
            with self.assertRaisesRegex(RuntimeError, "interrupted"):
                self.manager.apply(self.sid, "clean", operation_id=self.key)
        fresh = WorkspaceManager(self.manager.root)
        self.assertEqual(fresh.operation_status(self.key)["status"], "pending")
        # Another edit may later occupy the expected version. Its marker must differ.
        fresh.apply(self.sid, "orient")
        self.assertEqual(fresh.operation_status(self.key)["status"], "pending")
        with self.assertRaisesRegex(ValueError, "pending"):
            fresh.apply(self.sid, "clean", operation_id=self.key)
        self.assertEqual(fresh.inspect(self.sid)["steps_used"], 2)
        self.assertEqual(fresh.inspect(self.sid)["version"], 1)

    def test_interruption_after_version_commit_recovers_result(self):
        with patch.object(
            self.manager, "_audit", side_effect=RuntimeError("lost reply")
        ):
            with self.assertRaisesRegex(RuntimeError, "lost reply"):
                self.manager.apply_batch(
                    self.sid, [{"operation": "orient"}], operation_id=self.key
                )
        fresh = WorkspaceManager(self.manager.root)
        saved = fresh.operation_status(self.key)
        self.assertEqual(saved["status"], "completed")
        self.assertEqual(
            fresh.apply_batch(
                self.sid, [{"operation": "orient"}], operation_id=self.key
            ),
            saved["result"],
        )
        self.assertEqual(fresh.inspect(self.sid)["steps_used"], 1)

    def test_separate_cli_workers_cannot_repeat_an_edit(self):
        cmd = [
            sys.executable,
            "-m",
            "agentic_mesh",
            "advanced",
            "agent-request",
            "--workspace",
            str(self.manager.root),
        ]
        request = json.dumps(
            {
                "name": "mesh_apply",
                "arguments": {
                    "session_id": self.sid,
                    "operation": "clean",
                    "operation_id": self.key,
                    "expected_version": 0,
                },
            }
        )

        def submit(_):
            run = subprocess.run(cmd, input=request, capture_output=True, text=True)
            self.assertIn(run.returncode, (0, 1), run.stderr)
            return json.loads(run.stdout)

        with ThreadPoolExecutor(max_workers=4) as pool:
            replies = list(pool.map(submit, range(4)))
        completed = self.manager.operation_status(self.key)
        self.assertEqual(completed["status"], "completed")
        self.assertTrue(any(reply["ok"] for reply in replies))
        for reply in replies:
            if reply["ok"]:
                self.assertEqual(reply["result"], completed["result"])
            else:
                self.assertIn("pending", reply["error"]["message"])
        self.assertEqual(self.manager.inspect(self.sid)["steps_used"], 1)
        self.assertEqual(self.manager.inspect(self.sid)["version"], 1)
