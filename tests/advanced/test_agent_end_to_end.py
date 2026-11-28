"""Real headless end-to-end flows. No LLM inference or user scene is mocked."""

from __future__ import annotations
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from mesh_repair_advanced.agent_tools import dispatch_agent_tool
from mesh_repair_advanced.runtime import BlenderRunner

BLENDER = BlenderRunner().executable


@unittest.skipUnless(BLENDER, "requires installed Blender executable")
class AgentEndToEndTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "workspace"

    def call(self, name, **arguments):
        reply = dispatch_agent_tool(
            {"id": "test", "name": name, "arguments": arguments},
            workspace_root=str(self.root),
            blender_executable=BLENDER,
            timeout=60,
            allow_code_execution=True,
        )
        self.assertTrue(reply["ok"], reply)
        return reply["result"]

    def build(self, extra="", parent=None):
        code = (
            """import bpy,bmesh
bpy.ops.mesh.primitive_cube_add(size=2)
obj=bpy.context.object;obj.name='GeneratedCube'
mat=bpy.data.materials.new('GeneratedWax');mat.diffuse_color=(.6,.2,.8,1);obj.data.materials.append(mat)
bm=bmesh.new();bm.from_mesh(obj.data);bmesh.ops.reverse_faces(bm,faces=list(bm.faces));bm.to_mesh(obj.data);bm.free()
"""
            + extra
        )
        arguments = {"code": code}
        if parent:
            arguments["parent_build_id"] = parent
        return self.call("mesh_build_from_code", **arguments)

    def test_from_zero_code_to_explore_observe_and_blender_copy(self):
        build = self.build()
        opened = self.call(
            "blender_open_object",
            blend_path=build["output_blend"],
            object_name="GeneratedCube",
        )
        sid = opened["session_id"]
        info = self.call("mesh_session_inspect", session_id=sid)
        self.assertEqual(info["diagnostics"]["inward_components"], 1)
        result = self.call("mesh_explore", session_id=sid, max_iterations=4)
        self.assertEqual(result["result"]["after"]["inward_components"], 0)
        self.assertEqual(result["result"]["status"], "needs_review")
        image = self.call(
            "mesh_observe", session_id=sid, views=["front"], resolution=64, samples=1
        )
        self.assertTrue(Path(image["images"][0]["path"]).is_file())
        destination = self.root / "exports" / "fixed.blend"
        exported = self.call(
            "blender_apply_candidate",
            session_id=sid,
            output_blend=str(destination),
            accept_needs_review=True,
        )
        scene = self.call("blender_scene_info", blend_path=str(destination))
        objects = {o["name"]: o for o in scene["objects"] if o["type"] == "MESH"}
        self.assertIn("GeneratedCube", objects)
        self.assertIn(exported["candidate_object"], objects)
        self.assertEqual(
            objects[exported["candidate_object"]]["materials"], ["GeneratedWax"]
        )
        self.assertEqual(objects[exported["candidate_object"]]["num_polygons"], 6)

    def test_gltf_asset_import_retains_materials_and_revision_audit(self):
        asset = Path(self.temp.name) / "synthetic_generator.glb"
        extra = f"\nbpy.ops.export_scene.gltf(filepath={str(asset)!r},export_format='GLB')\n"
        build = self.build(extra)
        opened = self.call(
            "mesh_session_open", input_path=str(asset), normalize_seams=True
        )
        sid = opened["session_id"]
        result = self.call("mesh_explore", session_id=sid, max_iterations=4)
        self.assertEqual(result["result"]["after"]["inward_components"], 0)
        self.assertTrue(Path(opened["origin"]["blend_path"]).is_file())
        self.assertEqual(result["result"]["after"]["num_components"], 1)
        source = self.call("mesh_read_build", build_id=build["build_id"])
        self.assertIn("reverse_faces", source["code"])
        revised = self.call(
            "mesh_build_from_code",
            code="import bpy\nbpy.ops.mesh.primitive_cube_add(size=2)\nbpy.context.object.name='RevisedCube'",
            parent_build_id=build["build_id"],
        )
        self.assertEqual(revised["parent_build_id"], build["build_id"])
        self.assertNotEqual(revised["source_code_sha256"], build["source_code_sha256"])
        listings = self.call("mesh_builds_list")
        self.assertEqual(len(listings["builds"]), 2)
        self.assertTrue(all(row["status"] == "completed" for row in listings["builds"]))

    def test_capabilities_and_benchmark_reach_configured_blender(self):
        capability = self.call("mesh_capabilities", backend="blender")
        self.assertIn("solidify", capability["operations"])
        report = self.call(
            "mesh_benchmark", backend="blender", case_ids=["healthy_tetra"]
        )
        self.assertGreater(len(report["cases"]), 0)
        self.assertEqual(report["counts"]["skipped"], 0)

    def test_failed_generated_code_is_audited_and_recoverable(self):
        reply = dispatch_agent_tool(
            {
                "name": "mesh_build_from_code",
                "arguments": {"code": 'raise RuntimeError("fixture failure")'},
            },
            workspace_root=str(self.root),
            blender_executable=BLENDER,
            allow_code_execution=True,
        )
        self.assertFalse(reply["ok"])
        listing = self.call("mesh_builds_list")["builds"]
        self.assertEqual(len(listing), 1)
        self.assertEqual(listing[0]["status"], "failed")
        read = self.call("mesh_read_build", build_id=listing[0]["build_id"])
        self.assertIn("fixture failure", read["code"])


if __name__ == "__main__":
    unittest.main()
