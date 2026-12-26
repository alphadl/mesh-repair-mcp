from __future__ import annotations
import json
from pathlib import Path
import tempfile
import unittest
import numpy as np
from mesh_repair_advanced import (
    MeshData,
    RepairPolicy,
    RepairSession,
    BackendUnavailable,
)
from mesh_repair_advanced.backends.numpy_backend import NumpyBackend
from mesh_repair_advanced.backends import get_backend


def tetra(offset=0):
    return MeshData(
        np.array([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]])
        + offset,
        np.array([[0, 2, 1], [0, 1, 3], [0, 3, 2], [1, 2, 3]]),
    )


class ControlledBackend(NumpyBackend):
    """Only verifies orchestration rollback, not native geometry algorithms."""

    name = "test_backend"
    supported_actions = ("clean", "orient", "voxel_remesh")

    def inspect(self, mesh):
        info = super().inspect(mesh)
        info["self_intersection"] = False
        info["self_intersection_verified"] = True
        return info

    def apply(self, mesh, operation, parameters):
        if operation == "voxel_remesh":
            mesh.vertices *= 10
            return mesh
        if operation == "orient" and parameters.get("num_threads") == 2:
            mesh.vertices[:] += 100
            raise RuntimeError("mutated backend copy before failing")
        return super().apply(mesh, operation, parameters)


class CoreTests(unittest.TestCase):
    def test_input_validation_no_fractional_indices_or_nan(self):
        with self.assertRaises(ValueError):
            MeshData(tetra().vertices, np.array([[0.0, 1.0, 2.0]]))
        with self.assertRaises(ValueError):
            MeshData(np.array([[np.nan, 0, 0]]), np.array([[0, 0, 0]]))
        with self.assertRaises(ValueError):
            RepairPolicy(max_steps=True)
        with self.assertRaises(ValueError):
            RepairPolicy(max_displacement_ratio=float("nan"))

    def test_diagnostics_read_only_and_unknown_is_not_success(self):
        mesh = tetra()
        before = mesh.fingerprint()
        session = RepairSession(mesh, backend="numpy")
        self.assertEqual(before, mesh.fingerprint())
        self.assertIs(session.inspect()["self_intersection"], False)
        self.assertTrue(session.inspect()["self_intersection_verified"])
        self.assertEqual(session.result().status, "needs_review")
        returned = session.mesh
        returned.vertices[:] = 999
        self.assertEqual(before, session.mesh.fingerprint())

    def test_surface_preserves_open_boundary(self):
        m = tetra()
        m.faces = m.faces[:3]
        s = RepairSession(m, backend="numpy")
        result = s.repair()
        self.assertEqual(result.after["boundary_edges"], 3)
        self.assertNotIn("fill_holes", [e["operation"] for e in result.events])

    def test_inward_and_inconsistent_winding_repaired(self):
        m = tetra()
        m.faces = m.faces[:, [0, 2, 1]]
        s = RepairSession(m, backend="numpy")
        self.assertEqual(s.inspect()["inward_components"], 1)
        s.apply("orient")
        self.assertGreater(s.inspect()["signed_volume"], 0)
        self.assertEqual(s.inspect()["inward_components"], 0)
        m = tetra()
        m.faces[0] = m.faces[0, [0, 2, 1]]
        s = RepairSession(m, backend="numpy")
        self.assertFalse(s.inspect()["winding_consistent"])
        self.assertEqual(s.apply("orient")["status"], "accepted")
        self.assertTrue(s.inspect()["winding_consistent"])

    def test_pinched_vertex_detected(self):
        a, b = tetra(), tetra(2)
        # Identify one vertex of two otherwise disjoint closed surfaces.
        vertices = np.concatenate([a.vertices, b.vertices[1:]])
        bfaces = np.where(b.faces == 0, 0, b.faces + 3)
        report = NumpyBackend().inspect(
            MeshData(vertices, np.concatenate([a.faces, bfaces]))
        )
        self.assertEqual(report["non_manifold_edges"], 0)
        self.assertGreater(report["non_manifold_vertices"], 0)

    def test_cleanup_and_noop_preservation(self):
        m = tetra()
        out = NumpyBackend().apply(m, "clean", {})
        np.testing.assert_array_equal(m.faces, out.faces)
        self.assertTrue(out.metadata["topology_preserved"])
        dirty = MeshData(
            np.vstack([m.vertices, m.vertices[0], [[9, 9, 9]]]),
            np.vstack([m.faces, [[4, 2, 1]], [[0, 0, 1]]]),
        )
        s = RepairSession(dirty, backend="numpy")
        event = s.apply("clean")
        self.assertEqual(event["status"], "accepted")
        self.assertEqual(s.inspect()["num_faces"], 4)
        self.assertEqual(s.inspect()["num_vertices"], 4)

    def test_small_legitimate_component_not_deleted_by_asset_scale(self):
        m = MeshData(
            np.array(
                [
                    [0.0, 0.0, 0.0],
                    [1e6, 0, 0],
                    [0, 1e6, 0],
                    [2, 2, 2],
                    [2.0001, 2, 2],
                    [2, 2.0001, 2],
                ]
            ),
            np.array([[0, 1, 2], [3, 4, 5]]),
        )
        self.assertEqual(NumpyBackend().inspect(m)["degenerate_faces"], 0)
        out = NumpyBackend().apply(m, "clean", {})
        self.assertEqual(len(out.faces), 2)

    def test_zero_area_distant_garbage_does_not_block_cleanup(self):
        m = tetra()
        dirty = MeshData(
            np.vstack([m.vertices, [[100, 0, 0], [101, 0, 0], [102, 0, 0]]]),
            np.vstack([m.faces, [[4, 5, 6]]]),
        )
        session = RepairSession(dirty, backend="numpy")
        self.assertEqual(session.apply("clean")["status"], "accepted")
        self.assertEqual(session.inspect()["num_faces"], 4)

    def test_correspondence_stays_false_after_later_orientation(self):
        m = tetra()
        m.vertices = np.vstack([m.vertices, m.vertices[0]])
        s = RepairSession(m, backend="numpy")
        self.assertEqual(s.apply("clean")["status"], "accepted")
        self.assertFalse(s.mesh.metadata["topology_preserved"])
        s.apply("orient")
        self.assertFalse(s.mesh.metadata["source_topology_preserved"])

    def test_rejected_action_not_ready_and_geometry_rolled_back(self):
        s = RepairSession(tetra(), backend=ControlledBackend())
        self.assertEqual(s.result().status, "ready")
        old = s.mesh.fingerprint()
        event = s.apply("union_components")
        self.assertEqual(event["status"], "rejected")
        self.assertEqual(s.result().status, "failed")
        self.assertEqual(old, s.mesh.fingerprint())

    def test_failing_mutating_backend_cannot_corrupt_session_or_input(self):
        mesh = tetra()
        old = mesh.fingerprint()
        s = RepairSession(mesh, backend=ControlledBackend())
        self.assertEqual(s.apply("orient", {"num_threads": 2})["status"], "error")
        self.assertEqual(s.mesh.fingerprint(), old)
        self.assertEqual(mesh.fingerprint(), old)

    def test_displacement_gate_rejects_reconstruction(self):
        s = RepairSession(
            tetra(),
            backend=ControlledBackend(),
            policy=RepairPolicy(allow_voxel_remesh=True),
        )
        old = s.mesh.fingerprint()
        event = s.apply("voxel_remesh")
        self.assertEqual(event["status"], "rejected")
        self.assertEqual(old, s.mesh.fingerprint())
        self.assertIn("shape change", " ".join(event["reasons"]))

    def test_action_budget_and_json_trace(self):
        s = RepairSession(tetra(), backend="numpy", policy=RepairPolicy(max_steps=1))
        s.apply("orient")
        self.assertEqual(s.apply("clean")["status"], "rejected")
        json.dumps(s.result().to_dict(), allow_nan=False)

    def test_invalid_arguments_never_poison_jsonl(self):
        with tempfile.TemporaryDirectory() as directory:
            s = RepairSession(tetra(), backend="numpy", checkpoint_dir=directory)
            for params in ({"distance": float("nan")}, {"strength": object()}):
                self.assertEqual(s.apply("clean", params)["status"], "rejected")
            json.dumps(s.result().to_dict(), allow_nan=False)
            for line in (Path(directory) / "trajectory.jsonl").read_text().splitlines():
                json.loads(line)
            from mesh_repair_advanced.io import load_mesh

            state = load_mesh(next(Path(directory).glob("*.npz")))
            self.assertEqual(state.fingerprint(), tetra().fingerprint())

    def test_blender_missing_is_actionable_without_importing_private_kernel(self):
        with self.assertRaises(BackendUnavailable):
            get_backend("blender")


if __name__ == "__main__":
    unittest.main()
