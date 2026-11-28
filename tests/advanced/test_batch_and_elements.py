"""Transaction accounting and bounded element addressing, without a native kernel."""

from pathlib import Path
import json, os, subprocess, sys, tempfile, unittest
import numpy as np
import mesh_repair_advanced
from mesh_repair_advanced import MeshData, RepairSession, RepairPolicy
from mesh_repair_advanced.elements import describe_elements
from mesh_repair_advanced.workspace import WorkspaceManager


def tetra():
    return MeshData(
        [[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]],
        np.array([[0, 2, 1], [0, 1, 3], [0, 3, 2], [1, 2, 3]]),
    )


class BatchAndElementTests(unittest.TestCase):
    def test_explicit_additive_cap_does_not_count_as_vertex_displacement(self):
        from mesh_repair_advanced.backends.numpy_backend import NumpyBackend

        closed = tetra()
        opened = MeshData(closed.vertices, closed.faces[:-1])

        class CapBackend(NumpyBackend):
            supported_actions = ("fill_holes",)

            def apply(self, mesh, operation, parameters):
                return closed.copy()

        session = RepairSession(
            opened,
            CapBackend(),
            RepairPolicy(allow_fill_holes=True, require_closed=True),
        )
        event = session.apply("fill_holes")
        self.assertEqual(event["status"], "accepted", event)
        self.assertTrue(event["shape_change"]["authorized_additive_patch"])
        self.assertGreater(
            event["shape_change"]["max_distance_ratio"],
            session.policy.max_displacement_ratio,
        )
        self.assertEqual(session.result().status, "needs_review")

    def test_patch_exception_cannot_hide_removal_of_an_original_face(self):
        from mesh_repair_advanced.backends.numpy_backend import NumpyBackend

        closed = tetra()
        opened = MeshData(closed.vertices, closed.faces[:-1])
        bad = MeshData(closed.vertices, closed.faces[1:])

        class BadCapBackend(NumpyBackend):
            supported_actions = ("fill_holes",)

            def apply(self, mesh, operation, parameters):
                return bad.copy()

        session = RepairSession(
            opened, BadCapBackend(), RepairPolicy(allow_fill_holes=True)
        )
        event = session.apply("fill_holes")
        self.assertEqual(event["status"], "rejected", event)
        self.assertEqual(session.mesh.fingerprint(), opened.fingerprint())

    def test_refinement_uses_surface_distance_instead_of_vertex_nearest_neighbor(self):
        from mesh_repair_advanced.core import _shape_change

        source = MeshData(
            [[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]],
            np.array([[0, 1, 2], [0, 2, 3]]),
        )
        candidate = MeshData(
            [[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0], [0.5, 0.5, 0]],
            np.array([[0, 1, 4], [1, 2, 4], [2, 3, 4], [3, 0, 4]]),
            {"topology_preserved": False},
        )
        shape = _shape_change(source, candidate)
        self.assertTrue(shape["measurement_valid"])
        self.assertEqual(shape["method"], "sampled_symmetric_surface_distance")
        self.assertLess(shape["max_distance_ratio"], 1e-12)

    def test_capabilities_expose_compound_permissions(self):
        session = RepairSession(
            tetra(), "numpy", RepairPolicy(allow_topology_change=True)
        )
        ops = {row["name"]: row for row in session.capabilities()["operations"]}
        self.assertEqual(
            ops["fill_patch"]["additional_permissions"], ["allow_fill_holes"]
        )
        self.assertEqual(
            ops["remesh_region"]["additional_permissions"], ["allow_shape_edit"]
        )
        self.assertFalse(ops["fill_patch"]["permitted"])
        self.assertFalse(ops["remesh_region"]["permitted"])

    def test_batch_reserves_children_and_commits_one_event(self):
        s = RepairSession(tetra(), "numpy", RepairPolicy(max_steps=3))
        original = s.mesh.fingerprint()
        event = s.apply_batch([{"operation": "orient"}, {"operation": "orient"}])
        self.assertEqual(event["status"], "accepted", event)
        self.assertTrue(event["committed"])
        self.assertEqual(s._steps, 2)
        self.assertEqual(len(s.events), 1)
        self.assertEqual(len(event["children"]), 2)
        self.assertEqual(original, s.mesh.fingerprint())

    def test_batch_budget_failure_does_not_execute_partial_prefix(self):
        s = RepairSession(tetra(), "numpy", RepairPolicy(max_steps=1))
        original = s.mesh.fingerprint()
        event = s.apply_batch([{"operation": "orient"}, {"operation": "orient"}])
        self.assertEqual(event["status"], "rejected")
        self.assertEqual(s._steps, 0)
        self.assertEqual(event["children"], [])
        self.assertEqual(original, s.mesh.fingerprint())

    def test_edge_indices_are_lexicographic_and_paginated(self):
        mesh = tetra()
        whole = describe_elements(mesh, "edges", limit=100)
        pairs = [tuple(row["vertex_indices"]) for row in whole["elements"]]
        self.assertEqual(pairs, sorted(pairs))
        self.assertEqual(whole["total"], 6)
        page = describe_elements(mesh, "edges", offset=2, limit=2)
        self.assertEqual(page["elements"], whole["elements"][2:4])
        self.assertEqual(page["next_offset"], 4)

    def test_boundary_loop_is_complete_and_has_incident_winding(self):
        source = tetra()
        mesh = MeshData(source.vertices, source.faces[:-1])
        report = describe_elements(mesh, "boundary_loops")
        self.assertEqual(report["total"], 1)
        row = report["elements"][0]
        self.assertTrue(row["complete"])
        self.assertEqual(set(row["vertex_indices"]), {1, 2, 3})
        self.assertIn(row["incident_winding"], ("same", "opposite"))

    def test_region_fingerprint_rejects_stale_addresses(self):
        with self.assertRaises(ValueError):
            describe_elements(
                tetra(), "faces", region={"face_indices": [0], "fingerprint": "0" * 64}
            )

    def test_oversized_loop_is_explicitly_incomplete(self):
        n = 4100
        theta = np.linspace(0, 2 * np.pi, n, endpoint=False)
        vertices = np.column_stack((np.cos(theta), np.sin(theta), np.zeros(n)))
        vertices = np.concatenate((vertices, [[0, 0, 0]]))
        faces = np.array([[n, i, (i + 1) % n] for i in range(n)])
        row = describe_elements(MeshData(vertices, faces), "boundary_loops")[
            "elements"
        ][0]
        self.assertEqual(row["vertex_count"], n)
        self.assertEqual(len(row["vertex_indices"]), 4096)
        self.assertFalse(row["complete"])

    def test_process_crash_consumes_complete_reserved_batch_budget(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            asset = root / "source.npz"
            mesh = tetra()
            np.savez(asset, vertices=mesh.vertices, faces=mesh.faces)
            manager = WorkspaceManager(root / "workspace")
            opened = manager.open(str(asset), backend="numpy", policy={"max_steps": 4})
            sid = opened["session_id"]
            before = manager.inspect(sid)
            code = """import os,sys
from mesh_repair_advanced.workspace import WorkspaceManager
from mesh_repair_advanced.backends.numpy_backend import NumpyBackend
NumpyBackend.apply=lambda *args,**kwargs:os._exit(23)
WorkspaceManager(sys.argv[1]).apply_batch(sys.argv[2],[{'operation':'orient'},{'operation':'orient'}])
"""
            env = dict(os.environ)
            env["PYTHONPATH"] = str(
                Path(mesh_repair_advanced.__file__).resolve().parent.parent
            )
            child = subprocess.run(
                [sys.executable, "-c", code, str(manager.root), sid],
                env=env,
                capture_output=True,
                timeout=15,
            )
            self.assertEqual(child.returncode, 23, child.stderr.decode())
            after = manager.inspect(sid)
            self.assertEqual(after["version"], before["version"])
            self.assertEqual(after["fingerprint"], before["fingerprint"])
            self.assertEqual(after["steps_remaining"], 2)


if __name__ == "__main__":
    unittest.main()
