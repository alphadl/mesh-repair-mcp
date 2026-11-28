"""Structured exploration actions through the advanced tool dispatcher."""

import json
from pathlib import Path
import tempfile
import unittest

import numpy as np

from mesh_repair_advanced.agent_tools import dispatch_agent_tool
from mesh_repair_advanced.planners import CallablePlanner, PlannerError, validate_plan
from mesh_repair_advanced.workspace import WorkspaceManager


class PlannerWorkflowTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        self.asset = root / "dirty.npz"
        np.savez(
            self.asset,
            vertices=[[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]],
            faces=[[0, 2, 1], [0, 1, 3], [1, 2, 3], [2, 0, 3], [0, 2, 1]],
        )
        self.manager = WorkspaceManager(root / "workspace")

    def open(self, steps):
        return self.manager.open(
            str(self.asset), backend="numpy", policy={"max_steps": steps}
        )["session_id"]

    def explore(self, sid, decisions):
        result = dispatch_agent_tool(
            {
                "name": "mesh_explore",
                "arguments": {
                    "session_id": sid,
                    "decisions": decisions,
                    "max_iterations": len(decisions),
                },
            },
            self.manager.root,
        )
        self.assertTrue(result["ok"], result)
        return result["result"]

    def test_branch_batch_verify_and_review_with_no_remaining_edits(self):
        original = self.open(2)
        actions = [
            {"action": "branch", "label": "alternative"},
            {
                "action": "apply_batch",
                "operations": [{"operation": "clean"}, {"operation": "orient"}],
            },
            {
                "action": "verify",
                "options": {"require_closed": True, "expected_components": 1},
            },
            {"action": "request_review", "reason": "inspect the repaired surface"},
        ]
        report = self.explore(original, actions)
        child = report["session_id"]
        self.assertNotEqual(child, original)
        self.assertEqual(report["start_session_id"], original)
        self.assertEqual(report["stop_reason"], "request_review")
        self.assertTrue(report["history"][1]["feedback"]["committed"])
        evidence = report["history"][2]["feedback"]
        self.assertEqual(evidence["status"], "pass")
        self.assertEqual(evidence["session_id"], child)
        self.assertEqual(evidence["version"], report["current_version"])
        self.assertEqual(report["result"]["status"], "needs_review")
        self.assertEqual(self.manager.inspect(child)["steps_remaining"], 0)
        self.assertEqual(
            self.manager.inspect(original)["diagnostics"]["duplicate_faces"], 1
        )
        self.assertEqual(self.manager.inspect(original)["version"], 0)
        self.assertEqual(report["result"]["after"]["duplicate_faces"], 0)
        self.assertEqual(
            json.loads(Path(report["trajectory_path"]).read_text())["session_id"], child
        )

    def test_restore_selects_an_earlier_version(self):
        sid = self.open(3)
        result = self.explore(
            sid,
            [
                {"action": "apply", "operation": "clean"},
                {"action": "restore", "version": 0},
                {"action": "request_review"},
            ],
        )
        self.assertEqual(result["stop_reason"], "request_review")
        self.assertEqual(result["current_version"], 2)
        self.assertEqual(result["result"]["after"]["duplicate_faces"], 1)
        self.assertEqual(self.manager.inspect(sid)["steps_used"], 1)

    def test_oversized_batch_and_exhausted_edit_do_not_mutate(self):
        sid = self.open(1)
        result = self.explore(
            sid,
            [
                {
                    "action": "apply_batch",
                    "operations": [{"operation": "clean"}, {"operation": "orient"}],
                }
            ],
        )
        self.assertEqual(result["stop_reason"], "action_budget")
        self.assertEqual(self.manager.inspect(sid)["steps_used"], 0)
        self.manager.apply(sid, "clean")
        result = self.explore(
            sid,
            [
                {"action": "verify", "reference": "none"},
                {"action": "apply", "operation": "orient"},
            ],
        )
        self.assertEqual(result["history"][0]["feedback"]["status"], "pass")
        self.assertEqual(result["stop_reason"], "action_budget")
        self.assertEqual(self.manager.inspect(sid)["version"], 1)

    def test_conflicting_concurrent_edit_is_not_undone_by_the_planner(self):
        sid = self.open(3)

        def caller(_obs):
            self.manager.apply(sid, "clean", expected_version=0)
            return {"action": "finish"}

        result = self.manager.explore(sid, planner=CallablePlanner(caller))
        self.assertEqual(result["stop_reason"], "session_changed")
        self.assertEqual(result["result"]["after"]["duplicate_faces"], 0)
        self.assertEqual(self.manager.inspect(sid)["version"], 1)

    def test_invalid_decisions_cannot_target_another_session_or_relax_policy(self):
        for decision in [
            {"action": "branch", "session_id": "0" * 32},
            {"action": "restore", "version": True},
            {
                "action": "apply_batch",
                "operations": [{"operation": "clean", "policy": {}}],
            },
            {"action": "apply_batch", "operations": []},
            {"action": "verify", "options": {"max_tests": -1}},
            {"action": "verify", "accepted": True},
        ]:
            with self.subTest(decision=decision), self.assertRaises(PlannerError):
                validate_plan(decision)
        sid = self.open(2)
        result = self.explore(
            sid,
            [
                {
                    "action": "apply_batch",
                    "operations": [
                        {"operation": "clean"},
                        {"operation": "solidify", "parameters": {"thickness": 0.1}},
                    ],
                },
                {"action": "request_review"},
            ],
        )
        self.assertFalse(result["history"][0]["feedback"]["committed"])
        self.assertEqual(self.manager.inspect(sid)["diagnostics"]["duplicate_faces"], 1)
