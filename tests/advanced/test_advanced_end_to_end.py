"""Real headless regressions for transactions, verification and attribute transfer.

All scenes are generated here. No private model or existing Blender scene is
opened, and no optional geometry kernel is replaced with a geometric mock.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

import numpy as np

from mesh_repair_advanced.agent_tools import dispatch_agent_tool
from mesh_repair_advanced.runtime import BlenderRunner


BLENDER = BlenderRunner().executable

FIXTURE_CODE = """import bpy,bmesh
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.mesh.primitive_cube_add(size=2)
closed=bpy.context.object
closed.name='ClosedCube'
bpy.ops.mesh.primitive_cube_add(size=2,location=(4,0,0))
source=bpy.context.object
source.name='AttributeSource'
for label,color in [('AttributeRed',(1,.1,.1,1)),('AttributeBlue',(.1,.1,1,1))]:
    material=bpy.data.materials.new(label)
    material.diffuse_color=color
    source.data.materials.append(material)
for polygon in source.data.polygons:
    polygon.material_index=polygon.index%2
source.data.uv_layers.active.name='SourceUV'
for polygon in source.data.polygons:
    for j,loop_index in enumerate(polygon.loop_indices):
        source.data.uv_layers.active.data[loop_index].uv=(((j==1) or (j==2)),j>=2)
group=source.vertex_groups.new(name='SourceWeight')
for vertex in source.data.vertices:
    group.add([vertex.index],(vertex.co.x+1)/2,'REPLACE')
paint=source.data.color_attributes.new(name='SourcePaint',type='FLOAT_COLOR',domain='POINT')
for vertex in source.data.vertices:
    paint.data[vertex.index].color=((vertex.co.x+1)/2,(vertex.co.y+1)/2,.25,1)
target=source.copy()
target.data=source.data.copy()
bpy.context.collection.objects.link(target)
target.name='RetopologyTarget'
bm=bmesh.new()
bm.from_mesh(target.data)
bmesh.ops.subdivide_edges(bm,edges=list(bm.edges),cuts=1,use_grid_fill=True)
bm.to_mesh(target.data)
bm.free()
target.data.materials.clear()
while target.data.uv_layers:
    target.data.uv_layers.remove(target.data.uv_layers[0])
while target.data.color_attributes:
    target.data.color_attributes.remove(target.data.color_attributes[0])
target.vertex_groups.clear()
far=target.copy()
far.data=target.data.copy()
bpy.context.collection.objects.link(far)
far.name='FarTarget'
far.location.x+=10
"""


@unittest.skipUnless(BLENDER, "requires an installed Blender executable")
class AdvancedAgentEndToEndTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture_temp = tempfile.TemporaryDirectory(prefix="mesh-advanced-fixture-")
        cls.fixture_root = Path(cls.fixture_temp.name)
        cls.fixture = cls.fixture_root / "synthetic.blend"
        reply = BlenderRunner(BLENDER, timeout=60, allow_code_execution=True).call(
            "build_from_code",
            {
                "code": FIXTURE_CODE,
                "output_blend": str(cls.fixture),
                "working_dir": str(cls.fixture_root / "code"),
            },
        )
        if not reply.get("ok"):
            cls.fixture_temp.cleanup()
            raise RuntimeError(reply)
        cls.fixture_hash = hashlib.sha256(cls.fixture.read_bytes()).hexdigest()

    @classmethod
    def tearDownClass(cls):
        cls.fixture_temp.cleanup()

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="mesh-advanced-test-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "workspace"

    def tearDown(self):
        self.assertEqual(
            hashlib.sha256(self.fixture.read_bytes()).hexdigest(), self.fixture_hash
        )

    def reply(self, name, **arguments):
        return dispatch_agent_tool(
            {"name": name, "arguments": arguments},
            workspace_root=str(self.root),
            blender_executable=BLENDER,
            timeout=60,
        )

    def call(self, name, **arguments):
        reply = self.reply(name, **arguments)
        self.assertTrue(reply.get("ok"), reply)
        return reply["result"]

    def open_cube(self, **policy):
        selected = {
            "allow_topology_change": True,
            "geometry_only": True,
            "max_steps": 12,
            **policy,
        }
        return self.call(
            "blender_open_object",
            blend_path=str(self.fixture),
            object_name="ClosedCube",
            profile="solid",
            policy=selected,
        )

    def inspect(self, session_id):
        return self.call("mesh_session_inspect", session_id=session_id, locate=False)

    @staticmethod
    def close_triangle_operations():
        return [
            {
                "operation": "delete_faces",
                "parameters": {"region": {"face_indices": [0]}},
            },
            {"operation": "fill_holes", "parameters": {}},
            {"operation": "orient", "parameters": {}},
        ]

    def test_batch_commits_closed_result_after_rejected_single_face_deletion(self):
        opened = self.open_cube()
        sid = opened["session_id"]
        before = self.inspect(sid)
        single = self.call(
            "mesh_apply",
            session_id=sid,
            operation="delete_faces",
            parameters={"region": {"face_indices": [0]}},
            expected_version=0,
        )
        self.assertEqual(single["event"]["status"], "rejected", single)
        self.assertEqual(single["result"]["output_fingerprint"], before["fingerprint"])
        self.assertTrue(
            any("opened" in reason for reason in single["event"]["reasons"])
        )
        batch = self.call(
            "mesh_apply_batch",
            session_id=sid,
            operations=self.close_triangle_operations(),
            expected_version=single["version"],
        )
        self.assertEqual(batch["event"]["status"], "accepted", batch)
        self.assertTrue(batch["event"]["committed"])
        self.assertEqual(batch["version"], single["version"] + 1)
        self.assertEqual(batch["event"]["reserved_steps"], 3)
        self.assertEqual(len(batch["event"]["children"]), 3)
        self.assertFalse(batch["event"]["children"][0]["diagnostics"]["is_closed"])
        self.assertTrue(batch["result"]["after"]["is_closed"])
        self.assertEqual(
            batch["result"]["after"]["num_faces"], before["diagnostics"]["num_faces"]
        )
        self.assertEqual(self.inspect(sid)["steps_used"], before["steps_used"] + 4)

    def test_batch_failure_discards_private_geometry_but_keeps_attempt_audit(self):
        sid = self.open_cube()["session_id"]
        before = self.inspect(sid)
        operations = self.close_triangle_operations()
        operations[1] = {
            "operation": "delete_faces",
            "parameters": {"region": {"face_indices": [999999]}},
        }
        batch = self.call(
            "mesh_apply_batch",
            session_id=sid,
            operations=operations,
            expected_version=0,
        )
        self.assertIn(batch["event"]["status"], ("rejected", "error"), batch)
        self.assertFalse(batch["event"]["committed"])
        self.assertEqual(batch["version"], 1)
        self.assertEqual(batch["event"]["reserved_steps"], 3)
        self.assertEqual(len(batch["event"]["children"]), 2)
        self.assertEqual(batch["event"]["children"][0]["status"], "executed_private")
        self.assertEqual(batch["event"]["children"][1]["status"], "error")
        after = self.inspect(sid)
        self.assertEqual(after["fingerprint"], before["fingerprint"])
        self.assertEqual(after["diagnostics"], before["diagnostics"])
        self.assertEqual(after["steps_used"], 3)
        self.assertEqual(batch["result"]["status"], "failed")

    def test_discovered_face_loop_drives_patch_transaction_and_stale_lookup_rejects(
        self,
    ):
        sid = self.open_cube()["session_id"]
        described = self.call(
            "mesh_elements", session_id=sid, kind="faces", limit=1, expected_version=0
        )
        self.assertEqual(len(described["elements"]), 1)
        face = described["elements"][0]
        self.assertEqual(face["index"], 0)
        self.assertEqual(len(set(face["vertex_indices"])), 3)
        batch = self.call(
            "mesh_apply_batch",
            session_id=sid,
            expected_version=0,
            operations=[
                {
                    "operation": "delete_faces",
                    "parameters": {"region": {"face_indices": [face["index"]]}},
                },
                {
                    "operation": "fill_patch",
                    "parameters": {
                        "loop": face["vertex_indices"],
                        "fair_iterations": 0,
                    },
                },
                {"operation": "orient"},
            ],
        )
        self.assertEqual(batch["event"]["status"], "accepted", batch)
        self.assertTrue(batch["result"]["after"]["is_closed"])
        stale = self.reply(
            "mesh_elements", session_id=sid, kind="faces", expected_version=0
        )
        self.assertFalse(stale["ok"], stale)

    def test_split_edges_accepts_preserved_surface_under_tight_displacement_limit(self):
        sid = self.open_cube(max_displacement_ratio=1e-6)["session_id"]
        before = self.inspect(sid)
        described = self.call(
            "mesh_elements", session_id=sid, kind="edges", limit=1, expected_version=0
        )
        edge = described["elements"][0]
        self.assertEqual(edge["incident_faces"], 2)
        result = self.call(
            "mesh_apply",
            session_id=sid,
            operation="split_edges",
            parameters={"edge_indices": [edge["index"]]},
            expected_version=0,
        )
        self.assertEqual(result["event"]["status"], "accepted", result)
        self.assertTrue(result["event"]["changed"])
        self.assertTrue(result["result"]["after"]["is_closed"])
        self.assertTrue(result["result"]["after"]["is_manifold"])
        self.assertEqual(
            result["result"]["after"]["num_vertices"],
            before["diagnostics"]["num_vertices"] + 1,
        )
        self.assertEqual(
            result["result"]["after"]["num_faces"],
            before["diagnostics"]["num_faces"] + 2,
        )
        shape = result["event"]["shape_change"]
        self.assertTrue(shape["sampled"])
        self.assertLess(shape["max_distance"], 1e-8)
        self.assertLessEqual(shape["max_distance_ratio"], 1e-6)
        self.assertEqual(result["result"]["status"], "needs_review")
        verification = self.call(
            "mesh_verify",
            session_id=sid,
            reference="initial",
            expected_version=result["version"],
            options={"surface_samples": 32, "max_surface_distance": 1e-6},
        )["verification"]
        self.assertLess(
            verification["metrics"]["surface_distance"]["max_distance"], 1e-8
        )
        self.assertTrue(verification["checks"]["surface_distance"]["sampled_pass"])
        self.assertEqual(
            verification["checks"]["surface_distance"]["status"], "unknown"
        )

    def test_batch_rejects_final_open_surface_and_retains_closed_input(self):
        sid = self.open_cube()["session_id"]
        before = self.inspect(sid)
        operations = [self.close_triangle_operations()[0], {"operation": "orient"}]
        batch = self.call("mesh_apply_batch", session_id=sid, operations=operations)
        self.assertEqual(batch["event"]["status"], "rejected", batch)
        self.assertFalse(batch["event"]["committed"])
        self.assertEqual(batch["result"]["output_fingerprint"], before["fingerprint"])
        self.assertTrue(batch["result"]["after"]["is_closed"])
        self.assertFalse(batch["event"]["after"]["is_closed"])
        self.assertEqual(self.inspect(sid)["steps_used"], 2)

    def test_batch_reserves_all_children_against_shared_branch_budget(self):
        sid = self.open_cube(max_steps=3)["session_id"]
        branch = self.call("mesh_branch", session_id=sid)
        self.call("mesh_apply", session_id=branch["session_id"], operation="orient")
        before = self.inspect(sid)
        self.assertEqual(before["steps_remaining"], 2)
        reply = self.reply(
            "mesh_apply_batch",
            session_id=sid,
            operations=self.close_triangle_operations(),
            expected_version=0,
        )
        self.assertFalse(reply["ok"], reply)
        after = self.inspect(sid)
        self.assertEqual(after["version"], before["version"])
        self.assertEqual(after["fingerprint"], before["fingerprint"])
        self.assertEqual(after["steps_used"], before["steps_used"])
        self.assertEqual(after["last_events"], before["last_events"])

    def test_stale_batch_cannot_consume_budget_or_create_a_version(self):
        sid = self.open_cube()["session_id"]
        before = self.inspect(sid)
        reply = self.reply(
            "mesh_apply_batch",
            session_id=sid,
            operations=self.close_triangle_operations(),
            expected_version=99,
        )
        self.assertFalse(reply["ok"], reply)
        after = self.inspect(sid)
        for key in ("version", "fingerprint", "steps_used", "last_events"):
            self.assertEqual(after[key], before[key], key)

    def test_batch_cannot_bypass_fill_permission_or_protected_indexing(self):
        for policy, reason in (
            ({"allow_fill_holes": False}, "allow_fill_holes"),
            ({"protected_vertices": [0]}, "protected vertices"),
        ):
            with self.subTest(policy=policy):
                sid = self.open_cube(**policy)["session_id"]
                before = self.inspect(sid)
                batch = self.call(
                    "mesh_apply_batch",
                    session_id=sid,
                    operations=self.close_triangle_operations(),
                )
                self.assertEqual(batch["event"]["status"], "rejected", batch)
                self.assertFalse(batch["event"]["committed"])
                self.assertEqual(
                    batch["result"]["output_fingerprint"], before["fingerprint"]
                )
                self.assertTrue(
                    any(reason in item for item in batch["event"]["reasons"]), batch
                )

    def test_noop_union_cannot_authorize_deletion_of_another_component(self):
        vertices = np.asarray(
            [
                [-1.0, -1, -1],
                [1.0, -1, -1],
                [1.0, 1, -1],
                [-1.0, 1, -1],
                [-1.0, -1, 1],
                [1.0, -1, 1],
                [1.0, 1, 1],
                [-1.0, 1, 1],
            ]
        )
        faces = np.asarray(
            [
                [0, 2, 1],
                [0, 3, 2],
                [4, 5, 6],
                [4, 6, 7],
                [0, 1, 5],
                [0, 5, 4],
                [1, 2, 6],
                [1, 6, 5],
                [2, 3, 7],
                [2, 7, 6],
                [3, 0, 4],
                [3, 4, 7],
            ]
        )
        source = Path(self.temp.name) / "two-components.npz"
        np.savez_compressed(
            source,
            vertices=np.vstack([vertices, vertices + [4.0, 0, 0]]),
            faces=np.vstack([faces, faces + 8]),
        )
        opened = self.call(
            "mesh_session_open",
            input_path=str(source),
            backend="blender",
            profile="solid",
            policy={
                "allow_topology_change": True,
                "allow_union": True,
                "allow_component_removal": False,
                "max_displacement_ratio": 1.0,
            },
        )
        sid = opened["session_id"]
        before = self.inspect(sid)
        self.assertEqual(before["diagnostics"]["num_components"], 2)
        batch = self.call(
            "mesh_apply_batch",
            session_id=sid,
            operations=[
                {
                    "operation": "delete_faces",
                    "parameters": {
                        "region": {"component": 1},
                        "remove_unused_vertices": True,
                    },
                },
                {"operation": "union_components"},
            ],
        )
        self.assertEqual(batch["event"]["status"], "rejected", batch)
        self.assertFalse(batch["event"]["committed"])
        self.assertEqual(batch["result"]["output_fingerprint"], before["fingerprint"])
        self.assertEqual(batch["result"]["after"]["num_components"], 2)

    def test_attribute_transfer_persists_actual_channels_on_new_retopology_copy(self):
        before = self.audit_scene(self.fixture)
        output = self.root / "exports" / "transferred.blend"
        result = self.call(
            "blender_transfer_attributes",
            blend_path=str(self.fixture),
            source_object="AttributeSource",
            target_object="RetopologyTarget",
            output_blend=str(output),
            options={
                "channels": ["uv", "materials", "normals", "vertex_groups"],
                "max_distance": 0.001,
            },
        )
        self.assertIn(result["status"], ("transferred", "needs_review"), result)
        self.assertTrue(result["originals_preserved"])
        self.assertFalse(result["geometry_modified"])
        self.assertEqual(result["mapping"]["vertex_coverage"], 1)
        self.assertEqual(result["mapping"]["corner_coverage"], 1)
        self.assertTrue(
            any("SourcePaint" in item for item in result["not_transferred"]), result
        )
        after = self.audit_scene(output)
        for name in before:
            self.assertEqual(after[name], before[name], name)
        candidate_name = result["candidate_object"]
        self.assertNotIn(candidate_name, before)
        candidate = after[candidate_name]
        target = before["RetopologyTarget"]
        self.assertEqual(candidate["vertices"], target["vertices"])
        self.assertEqual(candidate["faces"], target["faces"])
        self.assertEqual(candidate["matrix_world"], target["matrix_world"])
        self.assertEqual(candidate["materials"], ["AttributeRed", "AttributeBlue"])
        self.assertEqual(set(candidate["material_indices"]), {0, 1})
        uv = np.asarray(candidate["uv"]["SourceUV"])
        self.assertTrue(np.isfinite(uv).all())
        self.assertGreater(float(uv.std()), 0.1)
        self.assertGreaterEqual(float(uv.min()), -1e-6)
        self.assertLessEqual(float(uv.max()), 1 + 1e-6)
        expected_weights = (np.asarray(candidate["vertices"])[:, 0] + 1) / 2
        np.testing.assert_allclose(
            candidate["groups"]["SourceWeight"], expected_weights, atol=1e-5
        )
        normals = np.asarray(candidate["normals"])
        self.assertTrue(np.isfinite(normals).all())
        np.testing.assert_allclose(np.linalg.norm(normals, axis=1), 1, atol=1e-5)

    def test_unmatched_attribute_transfer_is_explicit_review_and_keeps_geometry(self):
        output = self.root / "exports" / "unmatched.blend"
        result = self.call(
            "blender_transfer_attributes",
            blend_path=str(self.fixture),
            source_object="AttributeSource",
            target_object="FarTarget",
            output_blend=str(output),
            options={"channels": ["uv", "vertex_groups"], "max_distance": 0.001},
        )
        self.assertEqual(result["status"], "needs_review", result)
        self.assertEqual(result["mapping"]["vertex_coverage"], 0)
        self.assertEqual(result["mapping"]["corner_coverage"], 0)
        self.assertTrue(result["warnings"])
        scene = self.audit_scene(output)
        self.assertEqual(
            scene[result["candidate_object"]]["vertices"],
            scene["FarTarget"]["vertices"],
        )
        self.assertEqual(
            scene[result["candidate_object"]]["matrix_world"],
            scene["FarTarget"]["matrix_world"],
        )

    def test_transfer_rejects_source_existing_output_and_internal_workspace_paths(self):
        output = self.root / "exports" / "already-exists.blend"
        output.parent.mkdir(parents=True)
        output.write_bytes(b"previous asset")
        blocked = self.root / "sessions" / "must-not-create.blend"
        for destination in (self.fixture, output, blocked):
            with self.subTest(destination=destination):
                reply = self.reply(
                    "blender_transfer_attributes",
                    blend_path=str(self.fixture),
                    source_object="AttributeSource",
                    target_object="RetopologyTarget",
                    output_blend=str(destination),
                    options={"channels": ["uv"]},
                )
                self.assertFalse(reply["ok"], reply)
        self.assertEqual(output.read_bytes(), b"previous asset")
        self.assertFalse(blocked.exists())

    def test_verify_identity_reports_exact_surface_evidence_without_changing_session(
        self,
    ):
        sid = self.open_cube()["session_id"]
        before = self.inspect(sid)
        reply = self.call(
            "mesh_verify",
            session_id=sid,
            expected_version=0,
            reference="initial",
            options={
                "surface_samples": 64,
                "max_surface_distance": 1e-6,
                "require_closed": True,
                "expected_components": 1,
            },
        )
        verification = reply["verification"]
        self.assertFalse(reply["geometry_status_overridden"])
        self.assertEqual(verification["reference_fingerprint"], before["fingerprint"])
        self.assertLess(
            verification["metrics"]["surface_distance"]["max_distance"], 1e-10
        )
        self.assertEqual(
            verification["coverage"]["surface_distance"], "exact_oriented_triangles"
        )
        self.assertTrue(verification["checks"]["surface_distance"]["exact_pass"])
        self.assertFalse(verification["checks"]["surface_distance"]["sampled_pass"])
        self.assertEqual(
            verification["checks"]["surface_distance"]["status"], "pass"
        )
        self.assertEqual(verification["checks"]["closed"]["status"], "pass")
        self.assertEqual(verification["checks"]["self_intersections"]["status"], "pass")
        self.assertEqual(verification["status"], "pass")
        after = self.inspect(sid)
        for key in ("version", "fingerprint", "steps_used", "last_events"):
            self.assertEqual(after[key], before[key], key)
        stale = self.reply("mesh_verify", session_id=sid, expected_version=99)
        self.assertFalse(stale["ok"], stale)

    def test_verify_detects_surface_deviation_from_initial_after_real_smoothing(self):
        sid = self.open_cube(allow_shape_edit=True, max_displacement_ratio=0.3)[
            "session_id"
        ]
        before = self.inspect(sid)
        vertices = self.call(
            "mesh_elements", session_id=sid, kind="vertices", limit=100
        )
        edited = self.call(
            "mesh_apply",
            session_id=sid,
            operation="smooth_region",
            parameters={
                "region": {
                    "vertex_indices": [item["index"] for item in vertices["elements"]]
                },
                "iterations": 1,
                "strength": 0.2,
            },
        )
        self.assertEqual(edited["event"]["status"], "accepted", edited)
        report = self.call(
            "mesh_verify",
            session_id=sid,
            expected_version=edited["version"],
            reference="initial",
            options={"surface_samples": 64, "max_surface_distance": 0.001},
        )["verification"]
        self.assertEqual(report["reference_fingerprint"], before["fingerprint"])
        self.assertGreater(report["metrics"]["surface_distance"]["max_distance"], 0.01)
        self.assertEqual(report["checks"]["surface_distance"]["status"], "fail")
        self.assertEqual(report["status"], "fail")
        self.assertEqual(self.inspect(sid)["version"], edited["version"])

    def test_verify_detects_shared_vertex_intersection_missed_by_legacy_bvh_scope(self):
        source = Path(self.temp.name) / "shared-vertex-crossing.npz"
        np.savez_compressed(
            source,
            vertices=np.asarray(
                [
                    [0.0, 0, 0],
                    [2.0, 0, 0],
                    [0, 2.0, 0],
                    [1.0, 0.25, -1.0],
                    [1.0, 0.25, 1.0],
                ]
            ),
            faces=np.asarray([[0, 1, 2], [0, 3, 4]]),
        )
        sid = self.call("mesh_session_open", input_path=str(source), backend="blender")[
            "session_id"
        ]
        before = self.inspect(sid)
        report = self.call("mesh_verify", session_id=sid, reference="none")[
            "verification"
        ]
        self.assertGreaterEqual(
            report["metrics"]["intersections"]["violation_count_at_least"], 1
        )
        self.assertEqual(report["checks"]["self_intersections"]["status"], "fail")
        self.assertEqual(report["status"], "fail")
        self.assertEqual(self.inspect(sid)["fingerprint"], before["fingerprint"])

    def test_verify_limited_search_and_missing_reference_do_not_pass(self):
        sid = self.open_cube()["session_id"]
        report = self.call(
            "mesh_verify",
            session_id=sid,
            reference="none",
            options={
                "max_tests": 1,
                "max_broadphase_tests": 1,
                "max_surface_distance": 0.01,
            },
        )["verification"]
        self.assertEqual(report["coverage"]["intersection_search"], "limited")
        self.assertEqual(report["checks"]["self_intersections"]["status"], "unknown")
        self.assertEqual(report["checks"]["reference_constraints"]["status"], "unknown")
        self.assertEqual(report["status"], "unknown")

    def audit_scene(self, blend_path):
        """Read actual saved data in a separate Blender, without saving the scene."""
        audit = Path(self.temp.name) / "scene-audit.json"
        script = """import bpy,json
from pathlib import Path
bpy.ops.wm.open_mainfile(filepath=BLEND_PATH)
objects={}
for obj in bpy.data.objects:
    if obj.type!='MESH':continue
    objects[obj.name]={
      'vertices': [list(v.co) for v in obj.data.vertices],
      'faces': [list(p.vertices) for p in obj.data.polygons],
      'matrix_world': [list(row) for row in obj.matrix_world],
      'materials': [m.name if m else None for m in obj.data.materials],
      'material_indices': [p.material_index for p in obj.data.polygons],
      'uv': {layer.name:[list(item.uv) for item in layer.data] for layer in obj.data.uv_layers},
      'groups': {group.name:[next((item.weight for item in vertex.groups if item.group==group.index),0)
                 for vertex in obj.data.vertices] for group in obj.vertex_groups},
      'colors': {layer.name:[list(item.color) for item in layer.data] for layer in obj.data.color_attributes},
      'normals': [list(item.vector) for item in obj.data.corner_normals],
    }
Path(AUDIT_PATH).write_text(json.dumps(objects,allow_nan=False))
""".replace("BLEND_PATH", repr(str(blend_path))).replace("AUDIT_PATH", repr(str(audit)))
        child = subprocess.run(
            [
                BLENDER,
                "--background",
                "--factory-startup",
                "--python-exit-code",
                "1",
                "--python-expr",
                script,
            ],
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(
            child.returncode, 0, child.stdout[-1500:] + child.stderr[-1500:]
        )
        return json.loads(audit.read_text())


if __name__ == "__main__":
    unittest.main()
