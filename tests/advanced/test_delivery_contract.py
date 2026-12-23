"""A transient verification or human review must never weaken a fixed delivery contract."""

from pathlib import Path
import tempfile
import unittest

import numpy as np

from mesh_repair_advanced.agent_tools import dispatch_agent_tool
from mesh_repair_advanced.workspace import WorkspaceManager


class DeliveryContractTests(unittest.TestCase):
    def setUp(self):
        self.place = tempfile.TemporaryDirectory()
        self.addCleanup(self.place.cleanup)
        self.directory = Path(self.place.name)
        self.manager = WorkspaceManager(self.directory / "work")
        self.source = self.directory / "part.npz"
        np.savez(
            self.source,
            vertices=[[0.0, 0, 0], [1.0, 0, 0], [0.0, 1, 0], [0.0, 0, 1]],
            faces=[[0, 2, 1], [0, 1, 3], [1, 2, 3], [0, 3, 2]],
        )

    def open(self, acceptance):
        return self.manager.open(
            str(self.source), backend="numpy", profile="solid", acceptance=acceptance
        )["session_id"]

    def test_evidence_can_clear_only_checks_it_independently_verified(self):
        sid = self.open({"expected_dimensions": [1, 1, 1]})
        evidence = self.manager.finalize(sid, expected_version=0)
        self.assertEqual(evidence["geometry_status"], "needs_review")
        self.assertEqual(evidence["verification"]["status"], "pass")
        self.assertEqual(evidence["delivery"]["status"], "ready")
        self.assertTrue(
            (
                self.manager.root
                / "evidence"
                / sid
                / (evidence["evidence_id"] + ".json")
            ).exists()
        )
        exported = self.manager.export(sid, self.directory / "candidate.npz")
        self.assertEqual(exported["evidence_id"], evidence["evidence_id"])
        self.assertFalse(exported["candidate_only"])
        child = self.manager.fork(sid)["session_id"]
        self.assertNotEqual(
            self.manager.finalize(child)["evidence_id"], evidence["evidence_id"]
        )
        self.manager.restore(sid, 0)
        with self.assertRaises(ValueError):
            self.manager.finalize(sid, expected_version=0)
        self.assertNotEqual(
            self.manager.finalize(sid)["evidence_id"], evidence["evidence_id"]
        )
        self.manager.set_backend(sid, "numpy")
        self.assertEqual(self.manager.finalize(sid)["version"], 2)

    def test_failed_dimensions_cannot_be_overridden_by_tools_or_export(self):
        sid = self.open({"expected_dimensions": [2, 2, 2]})
        self.assertEqual(
            self.manager.verify(sid, options={"tolerance": 1e-6})["verification"][
                "status"
            ],
            "pass",
        )
        result = self.manager.finalize(sid)
        self.assertEqual(
            result["verification"]["checks"]["dimensions"]["status"], "fail"
        )
        self.assertEqual(result["delivery"]["status"], "failed")
        for arguments in ({"options": {"dimension_tolerance": 100}}, {"unit_scale": 2}):
            reply = dispatch_agent_tool(
                {
                    "name": "mesh_finalize",
                    "arguments": {"session_id": sid, **arguments},
                },
                workspace_root=str(self.manager.root),
            )
            self.assertFalse(reply["ok"])
        with self.assertRaises(ValueError):
            self.manager.export(
                sid, self.directory / "bad.npz", accept_needs_review=True
            )
        self.assertFalse((self.directory / "bad.npz").exists())

    def test_sampled_evidence_stays_reviewable(self):
        # Repair winding so the candidate differs from the initial oriented
        # triangles. Zero observed positional distance is still only sampled.
        with np.load(self.source, allow_pickle=False) as original:
            vertices, faces = original["vertices"], original["faces"]
        faces[0] = faces[0, [0, 2, 1]]
        np.savez(self.source, vertices=vertices, faces=faces)
        sid = self.open({"max_surface_distance": 0.1, "surface_samples": 8})
        changed = self.manager.apply(sid, "orient")
        self.assertEqual(changed["event"]["status"], "accepted")
        self.assertTrue(changed["event"]["changed"])
        evidence = self.manager.finalize(sid)
        self.assertEqual(evidence["delivery"]["status"], "needs_review")
        self.assertEqual(
            evidence["verification"]["checks"]["surface_distance"]["status"], "unknown"
        )
        with self.assertRaises(ValueError):
            self.manager.export(sid, self.directory / "review.npz")
        written = self.manager.export(
            sid, self.directory / "review.npz", accept_needs_review=True
        )
        self.assertTrue(written["candidate_only"])

    def test_invalid_contract_is_rejected_before_open(self):
        for contract in (
            {"require_closed": False},
            {"unit_scale": 0.5},
            {"dimension_tolerance": 99},
            {"expected_dimensions": [1, -1, 2]},
            {"tolerance": 0},
        ):
            with self.subTest(contract=contract), self.assertRaises(ValueError):
                self.open(contract)

    def test_loose_vertex_cannot_satisfy_a_surface_dimension(self):
        with np.load(self.source, allow_pickle=False) as original:
            vertices = np.vstack([original["vertices"], [100, 100, 100]])
            faces = original["faces"]
        np.savez(self.source, vertices=vertices, faces=faces)
        sid = self.open({"expected_dimensions": [100, 100, 100]})
        evidence = self.manager.finalize(sid)
        check = evidence["verification"]["checks"]["dimensions"]
        self.assertEqual(check["actual"], [1.0, 1.0, 1.0])
        self.assertEqual(check["status"], "fail")
        self.assertEqual(evidence["delivery"]["status"], "failed")

    def test_rejected_last_edit_blocks_ready_until_an_explicit_restore(self):
        sid = self.open({})
        ready = self.manager.finalize(sid, expected_version=0)
        self.assertEqual(ready["delivery"]["status"], "ready")
        edit = self.manager.apply(
            sid, "voxel_remesh", {"voxel_size": 0.1}, expected_version=0
        )
        self.assertIn(edit["event"]["status"], ["rejected", "error"])
        failure = self.manager.finalize(sid, expected_version=1)
        self.assertEqual(failure["fingerprint"], ready["fingerprint"])
        self.assertNotEqual(failure["evidence_id"], ready["evidence_id"])
        self.assertEqual(failure["delivery"]["status"], "failed")
        with self.assertRaises(ValueError):
            self.manager.export(
                sid, self.directory / "failed.npz", accept_needs_review=True
            )
        self.manager.restore(sid, 0, expected_version=1)
        restored = self.manager.finalize(sid, expected_version=2)
        self.assertEqual(restored["delivery"]["status"], "ready")
        self.assertNotEqual(restored["evidence_id"], ready["evidence_id"])

    def test_blender_contract_uses_local_geometry_and_gates_both_outputs(self):
        import os
        import shutil

        from mesh_repair_advanced.io import load_mesh
        from mesh_repair_advanced.runtime import BlenderRunner

        executable = os.environ.get("AGENTIC_MESH_BLENDER") or shutil.which("blender")
        if not executable:
            self.skipTest("requires a Blender executable")
        runner = BlenderRunner(executable, timeout=60, allow_code_execution=True)
        source = self.directory / "scaled.blend"
        fixture = runner.call(
            "build_from_code",
            {
                "working_dir": str(self.directory / "build"),
                "output_blend": str(source),
                "code": """import bpy
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.mesh.primitive_cube_add(size=2, calc_uvs=False)
obj = bpy.context.object
obj.name = 'Scaled'
obj.scale = (2, 3, 4)
obj.location = (9, 8, 7)
bpy.context.scene.unit_settings.system = 'METRIC'
bpy.context.scene.unit_settings.scale_length = 0.01
""",
            },
        )
        self.assertTrue(fixture["ok"], fixture)
        initial_bytes = source.read_bytes()

        def request(tool_name, **arguments):
            return dispatch_agent_tool(
                {"name": tool_name, "arguments": arguments},
                workspace_root=str(self.manager.root),
                blender_executable=executable,
                timeout=60,
            )

        def invoke(tool_name, **arguments):
            reply = request(tool_name, **arguments)
            self.assertTrue(reply["ok"], reply)
            return reply["result"]

        def open_scaled(dimensions):
            return invoke(
                "blender_open_object",
                blend_path=str(source),
                object_name="Scaled",
                profile="solid",
                acceptance={"expected_dimensions": dimensions},
            )["session_id"]

        # The geometric contract is measured in local mesh coordinates. The
        # scaled object's world-space dimensions (4, 6, 8) are diagnostic context.
        ready = open_scaled([2, 2, 2])
        evidence = invoke("mesh_finalize", session_id=ready, expected_version=0)
        self.assertEqual(evidence["delivery"]["status"], "ready")
        self.assertEqual(evidence["coordinate_space"], "object_local")
        context = evidence["coordinate_context"]
        self.assertAlmostEqual(context["scene_scale_length"], 0.01)
        world = np.array(context["matrix_world"])
        np.testing.assert_allclose(world.diagonal()[:3], [2, 3, 4])
        np.testing.assert_allclose(world[:3, 3], [9, 8, 7])
        npz = self.directory / "ready.npz"
        exported = invoke(
            "mesh_export", session_id=ready, output_path=str(npz), expected_version=0
        )
        self.assertEqual(load_mesh(npz).fingerprint(), evidence["fingerprint"])
        self.assertEqual(exported["evidence_id"], evidence["evidence_id"])
        self.assertFalse(exported["candidate_only"])
        stl = self.directory / "ready.stl"
        receipt = invoke(
            "mesh_export", session_id=ready, output_path=str(stl), expected_version=0
        )
        self.assertEqual(receipt["evidence_id"], evidence["evidence_id"])
        self.assertEqual(receipt["readback"]["status"], "ready")
        fingerprint = load_mesh(stl).fingerprint()
        self.assertEqual(receipt["readback"]["fingerprint"], fingerprint)
        reopened_stl = invoke(
            "mesh_session_open",
            input_path=str(stl),
            profile="solid",
            acceptance={"expected_components": 1, "expected_genus": 0},
        )
        checked = invoke("mesh_finalize", session_id=reopened_stl["session_id"])
        self.assertEqual(checked["fingerprint"], fingerprint)
        self.assertEqual(checked["delivery"]["status"], "ready")
        output = self.directory / "ready.blend"
        written = invoke(
            "blender_apply_candidate",
            session_id=ready,
            output_blend=str(output),
            name="Delivered",
            expected_version=0,
        )
        self.assertFalse(written["candidate_only"])
        self.assertEqual(written["evidence_id"], evidence["evidence_id"])
        reopened = self.directory / "reopened.npz"
        result = runner.call(
            "snapshot",
            {
                "blend_path": str(output),
                "object_name": "Delivered",
                "output_path": str(reopened),
            },
        )
        self.assertTrue(result["ok"], result)
        mesh = load_mesh(reopened)
        self.assertEqual(mesh.fingerprint(), evidence["fingerprint"])
        np.testing.assert_allclose(
            mesh.metadata["blender_source"]["matrix_world"], world
        )
        refused = open_scaled([4, 6, 8])
        for name, field, extension in [
            ("mesh_export", "output_path", ".npz"),
            ("blender_apply_candidate", "output_blend", ".blend"),
        ]:
            filename = self.directory / ("refused" + extension)
            denied = request(
                name,
                session_id=refused,
                expected_version=0,
                accept_needs_review=True,
                **{field: str(filename)},
            )
            self.assertFalse(denied["ok"], denied)
            self.assertIn("Failed", denied["error"]["message"])
            self.assertFalse(filename.exists())
        self.assertEqual(source.read_bytes(), initial_bytes)
