from __future__ import annotations
import json
from pathlib import Path
import tempfile
import subprocess
import sys
import unittest
import numpy as np
from mesh_repair_advanced import MeshData, RepairPolicy, RepairSession
from mesh_repair_advanced.io import save_mesh
from mesh_repair_advanced.workspace import WorkspaceManager
from mesh_repair_advanced.agent_tools import dispatch_agent_tool, list_agent_tools
from mesh_repair_advanced.planners import ScriptedPlanner, CallablePlanner


def tetra():
    return MeshData(
        np.array([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]),
        np.array([[0, 2, 1], [0, 1, 3], [0, 3, 2], [1, 2, 3]]),
    )


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.input = self.root / "input.npz"
        save_mesh(tetra(), self.input)
        self.manager = WorkspaceManager(self.root / "work")
        self.sid = self.manager.open(str(self.input), backend="numpy")["session_id"]

    def test_compare_requires_distinct_session_ids(self):
        child = self.manager.fork(self.sid)["session_id"]
        manifest = self.manager._read(self.sid)
        log = self.manager.root / "jobs" / (manifest["job_id"] + ".jsonl")
        before = log.read_bytes()
        for ids in ([child, child], [self.sid, child, self.sid]):
            with self.subTest(ids=ids):
                with self.assertRaisesRegex(ValueError, "distinct session IDs"):
                    self.manager.compare(ids)
                self.assertEqual(log.read_bytes(), before)

        # An unchanged fork is a distinct branch, even with identical geometry.
        self.assertNotEqual(self.sid, child)
        comparison = self.manager.compare([self.sid, child])
        candidates = comparison["candidates"]
        self.assertEqual({row["session_id"] for row in candidates}, {self.sid, child})
        self.assertEqual(len(candidates), 2)
        self.assertEqual(candidates[0]["quality_key"], candidates[1]["quality_key"])
        self.assertEqual(log.read_bytes(), before)

    def test_compare_keeps_existing_input_validation(self):
        other = self.manager.open(str(self.input), backend="numpy")["session_id"]
        for ids in ([], [self.sid], [self.sid] * 17, (self.sid, other)):
            with self.subTest(ids=ids), self.assertRaisesRegex(ValueError, r"2\.\.16"):
                self.manager.compare(ids)
        for invalid in ([], {}, 1, "not-an-id"):
            with self.subTest(invalid=invalid), self.assertRaisesRegex(
                ValueError, "32-character identifier"
            ):
                self.manager.compare([self.sid, invalid])
        with self.assertRaisesRegex(ValueError, "unknown session_id"):
            self.manager.compare([self.sid, "0" * 32])
        with self.assertRaisesRegex(ValueError, "one task"):
            self.manager.compare([self.sid, other])

    def test_persistence_versions_and_stale_guard(self):
        manager = WorkspaceManager(self.root / "work")
        result = manager.apply(self.sid, "orient", expected_version=0)
        self.assertEqual(result["version"], 1)
        with self.assertRaises(ValueError):
            manager.apply(self.sid, "clean", expected_version=0)
        self.assertEqual(manager.get_result(self.sid)["version"], 1)
        self.assertEqual(len(manager.list_sessions()["sessions"]), 1)

    def test_fork_restore_share_budget(self):
        limited = self.manager.open(
            str(self.input), backend="numpy", policy={"max_steps": 1}
        )["session_id"]
        child = self.manager.fork(limited)["session_id"]
        self.assertEqual(
            self.manager.apply(child, "orient")["event"]["status"], "accepted"
        )
        self.manager.restore(limited, 0)
        feedback = self.manager.apply(limited, "clean")
        self.assertEqual(feedback["event"]["status"], "rejected")
        self.assertIn("budget", " ".join(feedback["event"]["reasons"]))
        self.assertEqual(
            self.manager.inspect(child, locate=False)["steps_remaining"], 0
        )

    def test_review_is_versioned_not_geometry_override(self):
        result = self.manager.record_review(
            self.sid, accepted=True, note="candidate viewed", reviewer="model"
        )
        self.assertFalse(result["geometry_status_overridden"])
        self.assertEqual(
            self.manager.get_result(self.sid)["result"]["status"], "needs_review"
        )
        self.manager.apply(self.sid, "orient")
        self.assertIsNone(self.manager.get_result(self.sid)["semantic_review"])

    def test_trajectory_bundle_contains_actual_branch_geometry_without_fake_rewards(
        self,
    ):
        import zipfile

        self.manager.apply(self.sid, "orient")
        child = self.manager.fork(self.sid)["session_id"]
        self.manager.record_review(child, accepted=False, note="needs visual iteration")
        path = self.root / "trace.zip"
        report = self.manager.export_trajectory(self.sid, str(path))
        self.assertEqual(report["sessions"], 2)
        self.assertFalse(report["reward_labels_provided"])
        with zipfile.ZipFile(path) as archive:
            document = json.loads(archive.read("trajectory.json"))
            geometry = document["sessions"][0]["original_geometry_path"]
            self.assertIn(geometry, archive.namelist())

    def test_export_requires_review_flag_and_never_original(self):
        with self.assertRaises(ValueError):
            self.manager.export(self.sid, str(self.root / "out.npz"))
        result = self.manager.export(
            self.sid, str(self.root / "out.npz"), accept_needs_review=True
        )
        self.assertTrue(result["candidate_only"])
        with self.assertRaises(ValueError):
            self.manager.export(
                self.sid, str(self.input), overwrite=True, accept_needs_review=True
            )
        original_blob = self.manager.root / self.manager._read(self.sid)["original"]
        before = original_blob.read_bytes()
        with self.assertRaises(ValueError):
            self.manager.export(
                self.sid, str(original_blob), overwrite=True, accept_needs_review=True
            )
        self.assertEqual(before, original_blob.read_bytes())

    def test_native_process_crash_releases_lock_and_consumes_budget(self):
        code = """import os,sys
from mesh_repair_advanced.backends.numpy_backend import NumpyBackend
import mesh_repair_advanced.core as core
from mesh_repair_advanced.workspace import WorkspaceManager
class Crash(NumpyBackend):
    def apply(self,*args,**kwargs):os._exit(23)
core.get_backend=lambda _:Crash()
WorkspaceManager(sys.argv[1]).apply(sys.argv[2],'orient')
"""
        run = subprocess.run(
            [sys.executable, "-c", code, str(self.manager.root), self.sid], timeout=10
        )
        self.assertEqual(run.returncode, 23)
        report = self.manager.inspect(self.sid, locate=False)
        self.assertEqual(report["steps_used"], 1)
        self.assertEqual(report["version"], 0)

    def test_observe_feedback_reaches_next_planner_observation(self):
        from unittest.mock import patch

        seen = []

        def decide(obs):
            seen.append(obs)
            return (
                {"action": "observe"}
                if len(seen) == 1
                else {"action": "request_review", "reason": "images inspected"}
            )

        with patch.object(
            self.manager, "observe", return_value={"images": [{"path": "test.png"}]}
        ):
            self.manager.explore(self.sid, planner=CallablePlanner(decide))
        self.assertEqual(seen[1]["images"], [{"path": "test.png"}])

    def test_rule_explores_real_cleanup_and_stops_for_unknown_check(self):
        original = tetra()
        dirty = MeshData(
            np.vstack([original.vertices, [[9, 9, 9]]]),
            np.vstack([original.faces, original.faces[:1]]),
        )
        path = self.root / "dirty.npz"
        save_mesh(dirty, path)
        sid = self.manager.open(str(path), backend="numpy")["session_id"]
        result = self.manager.explore(sid, max_iterations=5)
        self.assertEqual(result["result"]["after"]["duplicate_faces"], 0)
        self.assertEqual(result["result"]["after"]["unused_vertices"], 0)
        self.assertEqual(result["result"]["status"], "needs_review")
        self.assertEqual(result["stop_reason"], "request_review")
        self.assertTrue(Path(result["trajectory_path"]).is_file())

    def test_invalid_planner_does_not_mutate_session(self):
        before = self.manager.get_result(self.sid)["result"]["output_fingerprint"]
        result = self.manager.explore(
            self.sid,
            planner=CallablePlanner(
                lambda _: {"action": "exec", "code": "raise SystemExit"}
            ),
        )
        self.assertEqual(result["stop_reason"], "planner_error")
        self.assertEqual(before, result["result"]["output_fingerprint"])

    def test_repeated_noop_cannot_infinite_loop(self):
        planner = ScriptedPlanner([{"action": "apply", "operation": "orient"}] * 10)
        result = self.manager.explore(self.sid, planner=planner, max_iterations=10)
        self.assertEqual(result["stop_reason"], "repeated_action_without_state_change")
        self.assertLess(result["iterations"], 10)

    def test_session_state_roundtrip_and_tamper_rejected(self):
        mesh = tetra()
        session = RepairSession(mesh, backend="numpy")
        session.apply("orient")
        state = session.state()
        restored = RepairSession.from_state(mesh, session.mesh, state)
        self.assertEqual(restored.mesh.fingerprint(), session.mesh.fingerprint())
        state["current_fingerprint"] = "bad"
        with self.assertRaises(ValueError):
            RepairSession.from_state(mesh, session.mesh, state)

    def test_task_reference_and_region_constraints_reach_observation_and_bundle(self):
        import base64, zipfile

        image = self.root / "reference.png"
        image.write_bytes(
            base64.b64decode(
                "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII="
            )
        )
        opened = self.manager.open(
            str(self.input),
            backend="numpy",
            task_description="Preserve the anchor",
            protected_regions=[{"vertex_indices": [0]}],
            reference_images=[str(image)],
        )
        report = self.manager.inspect(opened["session_id"])
        self.assertEqual(report["task"]["description"], "Preserve the anchor")
        self.assertEqual(list(report["policy"]["protected_vertices"]), [0])
        self.assertTrue(Path(report["images"][0]["path"]).is_file())
        output = self.root / "with_reference.zip"
        self.manager.export_trajectory(opened["session_id"], str(output))
        with zipfile.ZipFile(output) as archive:
            doc = json.loads(archive.read("trajectory.json"))
            self.assertIn(
                doc["sessions"][0]["task"]["reference_images"][0]["path"],
                archive.namelist(),
            )

    def test_backend_switch_keeps_original_and_budget(self):
        self.manager.apply(self.sid, "orient")
        before = self.manager.get_result(self.sid)["result"]["output_fingerprint"]
        switched = self.manager.set_backend(self.sid, "numpy", expected_version=1)
        self.assertFalse(switched["action_budget_reset"])
        self.assertEqual(self.manager.inspect(self.sid, locate=False)["steps_used"], 1)
        self.assertEqual(switched["result"]["output_fingerprint"], before)
        self.manager.restore(self.sid, 0)
        self.assertEqual(self.manager._read(self.sid)["backend"], "numpy")

    def test_protected_vertices_reject_shape_and_loss_of_mapping(self):
        class Move:
            name = "test"
            supported_actions = ("orient",)

            def inspect(self, m):
                from mesh_repair_advanced.backends.numpy_backend import NumpyBackend

                return NumpyBackend().inspect(m)

            def apply(self, m, operation, parameters):
                m.vertices[0] += 0.001
                m.metadata["topology_preserved"] = True
                return m

        s = RepairSession(
            tetra(), backend=Move(), policy=RepairPolicy(protected_vertices=(0,))
        )
        self.assertEqual(s.apply("orient")["status"], "rejected")
        self.assertIn("protected", " ".join(s.events[-1]["reasons"]))

    def test_agent_tools_use_strict_disabled_code_and_persistent_ids(self):
        names = {x["name"] for x in list_agent_tools()}
        self.assertNotIn("mesh_build_from_code", names)
        self.assertIn(
            "mesh_build_from_code",
            {x["name"] for x in list_agent_tools(allow_code_execution=True)},
        )
        reply = dispatch_agent_tool(
            {
                "name": "mesh_apply",
                "arguments": {"session_id": self.sid, "operation": "orient"},
            },
            workspace_root=str(self.root / "work"),
        )
        self.assertTrue(reply["ok"], reply)
        reply = dispatch_agent_tool(
            {"name": "mesh_build_from_code", "arguments": {"code": "raise SystemExit"}},
            workspace_root=str(self.root / "work"),
        )
        self.assertFalse(reply["ok"])
        from unittest.mock import patch

        with patch(
            "mesh_repair_advanced.agent_tools._runner",
            side_effect=AssertionError("must validate before runtime"),
        ):
            reply = dispatch_agent_tool(
                {
                    "name": "mesh_session_open",
                    "arguments": {
                        "input_path": "scene.blend",
                        "geometry_only": "false",
                    },
                },
                workspace_root=str(self.root / "work"),
            )
        self.assertFalse(reply["ok"])
        self.assertIn("boolean", reply["error"]["message"])
        reply = dispatch_agent_tool(
            {
                "name": "mesh_apply",
                "arguments": {"session_id": "../../x", "operation": "orient"},
            },
            workspace_root=str(self.root / "work"),
        )
        self.assertFalse(reply["ok"])


if __name__ == "__main__":
    unittest.main()
