from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest
from unittest.mock import patch

from agentic_mesh.geometry import Surface
from agentic_mesh.workspace import Workspace, WorkspaceError


class WorkspaceContracts(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.store = Workspace(self.directory)
        self.original = Surface(
            [[7, 7, 7], [0, 0, 0], [1, 0, 0], [0, 1, 0]],
            [[1, 2, 3]],
        )
        self.session = self.store.open(self.original)

    def test_round_trip_and_inspect_candidate_without_editing_original(self):
        staged = self.store.propose(self.session, "compact")
        self.assertTrue(staged["admissible"])
        self.assertEqual(staged["current"]["unused_vertices"], 1)
        self.assertEqual(staged["preview"]["unused_vertices"], 0)
        self.assertEqual(self.original.digest, self.store.surface(self.session).digest)
        reopened = Workspace(self.directory)
        accepted = reopened.accept(
            self.session, staged["candidate_id"], expected_version=0
        )
        surface, report = reopened.snapshot(self.session)
        self.assertEqual(
            (report["version"], surface.digest), (1, staged["candidate_digest"])
        )
        self.assertEqual(report, accepted)
        self.assertEqual(report["before"]["unused_vertices"], 1)
        self.assertEqual(report["current"]["unused_vertices"], 0)
        self.assertEqual(report["status"], "needs_review")
        self.assertTrue(
            any(
                "self-intersection" in reason.lower()
                for reason in report["review_reasons"]
            )
        )

    def test_cleanup_can_reveal_a_preexisting_winding_conflict(self):
        # The third face is the reverse-wound duplicate of the first. Its
        # presence masks the shared-edge conflict between the two unique faces.
        mesh = Surface(
            [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)],
            [(0, 1, 2), (0, 3, 2), (0, 2, 1)],
        )
        session = self.store.open(mesh)
        cleaned = self.store.propose(session, "clean")
        self.assertTrue(cleaned["admissible"], cleaned["reasons"])
        state = self.store.accept(session, cleaned["candidate_id"])
        self.assertEqual(state["current"]["winding_conflicts"], 1)
        oriented = self.store.propose(session, "orient")
        final = self.store.accept(session, oriented["candidate_id"])
        self.assertEqual(final["current"]["winding_conflicts"], 0)
        self.assertEqual(final["current"]["triangles"], 2)
        self.assertEqual(self.store.undo(session)["digest"], state["digest"])

    def test_cleanup_must_not_introduce_a_new_winding_conflict(self):
        points = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)]
        original = Surface(points, [(0, 1, 2), (0, 2, 3), (0, 2, 1)])
        damaged = Surface(points, [(0, 1, 2), (0, 3, 2)])
        session = self.store.open(original)
        with patch("agentic_mesh.workspace.edit_surface", return_value=damaged):
            proposed = self.store.propose(session, "clean")
        self.assertFalse(proposed["admissible"])
        with self.assertRaises(WorkspaceError) as denied:
            self.store.accept(session, proposed["candidate_id"])
        self.assertEqual(denied.exception.code, "policy_refused")
        self.assertEqual(self.store.surface(session).digest, original.digest)

    def test_snapshot_only_returns_the_requested_revision(self):
        stored = self.store.propose(self.session, "compact")
        self.store.accept(self.session, stored["candidate_id"])
        with self.assertRaises(WorkspaceError) as denied:
            self.store.snapshot(self.session, expected_version=0)
        self.assertEqual(denied.exception.code, "stale_version")
        mesh, report = self.store.snapshot(self.session, expected_version=1)
        self.assertEqual(mesh.digest, report["digest"])

    def test_undo_and_branch_never_make_an_old_proposal_applicable(self):
        old = self.store.propose(self.session, "compact")
        edit = self.store.propose(self.session, "compact")
        self.store.accept(self.session, edit["candidate_id"])
        restored = self.store.undo(self.session)
        self.assertEqual(
            (restored["version"], restored["digest"]), (2, self.original.digest)
        )
        with self.assertRaises(WorkspaceError) as stale:
            self.store.accept(self.session, old["candidate_id"])
        self.assertEqual(stale.exception.code, "stale_candidate")
        newer = self.store.propose(self.session, "clean", expected_version=2)
        self.store.accept(self.session, newer["candidate_id"])
        self.store.undo(self.session)
        with self.assertRaises(WorkspaceError) as absent:
            self.store.undo(self.session)
        self.assertEqual(absent.exception.code, "no_parent")
        self.assertEqual(self.store.inspect(self.session)["version"], 4)

    def test_declined_candidate_stays_declined_and_is_scoped_to_its_session(self):
        proposal = self.store.propose(self.session, "compact")["candidate_id"]
        second = self.store.open(self.original)
        with self.assertRaises(WorkspaceError) as unknown:
            self.store.accept(second, proposal)
        self.assertEqual(unknown.exception.code, "unknown_candidate")
        rejected = self.store.reject(self.session, proposal)
        self.assertEqual(
            (rejected["digest"], rejected["version"]), (self.original.digest, 0)
        )
        with self.assertRaises(WorkspaceError) as decided:
            self.store.accept(self.session, proposal)
        self.assertEqual(decided.exception.code, "candidate_decided")
        self.assertEqual(
            [event["kind"] for event in self.store.trace(self.session)],
            ["open", "propose", "reject"],
        )

    def test_stale_client_version_cannot_create_proposal_or_undo(self):
        self.store.accept(
            self.session, self.store.propose(self.session, "compact")["candidate_id"]
        )
        for call in [
            lambda: self.store.propose(self.session, "clean", expected_version=0),
            lambda: self.store.undo(self.session, expected_version=0),
        ]:
            with self.assertRaises(WorkspaceError) as stale:
                call()
            self.assertEqual(stale.exception.code, "stale_version")
        self.assertEqual(len(self.store.trace(self.session)), 3)

    def test_accept_refuses_a_measurable_topology_regression(self):
        # Simulate a buggy future editor returning duplicated triangles.
        damaged = Surface(
            self.original.points, [*self.original.triangles, *self.original.triangles]
        )
        with patch("agentic_mesh.workspace.edit_surface", return_value=damaged):
            proposed = self.store.propose(self.session, "clean")
        self.assertFalse(proposed["admissible"])
        self.assertTrue(any("duplicate_faces" in text for text in proposed["reasons"]))
        with self.assertRaises(WorkspaceError) as denied:
            self.store.accept(self.session, proposed["candidate_id"])
        self.assertEqual(denied.exception.code, "policy_refused")
        self.assertEqual(
            self.store.inspect(self.session)["digest"], self.original.digest
        )
        self.assertEqual(
            [row["kind"] for row in self.store.trace(self.session)], ["open", "propose"]
        )
        self.store.reject(self.session, proposed["candidate_id"])

    def test_two_writers_only_one_can_commit_from_same_source(self):
        first = self.store.propose(self.session, "compact")["candidate_id"]
        second = self.store.propose(self.session, "compact")["candidate_id"]
        barrier = Barrier(2)

        def decide(candidate):
            barrier.wait(timeout=5)
            try:
                return self.store.accept(self.session, candidate)["version"]
            except WorkspaceError as conflict:
                return conflict.code

        with ThreadPoolExecutor(max_workers=2) as workers:
            results = list(workers.map(decide, [first, second]))
        self.assertCountEqual(results, [1, "stale_candidate"])
        self.assertEqual(
            sum(e["kind"] == "accept" for e in self.store.trace(self.session)), 1
        )
