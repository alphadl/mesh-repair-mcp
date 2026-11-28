"""Real Blender cross-object inspection and assembly tests, no user scene."""

from __future__ import annotations
import importlib.util
from pathlib import Path
import sys, unittest

HAS_BPY = importlib.util.find_spec("bpy") is not None
if HAS_BPY:
    import bpy, bmesh
    from mesh_repair_advanced.runtime.scene_ops import (
        inspect_interactions,
        combine_objects,
    )


@unittest.skipUnless(HAS_BPY, "requires Blender Python")
class SceneOperationTests(unittest.TestCase):
    def setUp(self):
        self.start_objects = set(bpy.data.objects)
        self.start_meshes = set(bpy.data.meshes)
        self.start_collections = set(bpy.data.collections)
        self.objects = []

    def tearDown(self):
        for obj in list(bpy.data.objects):
            if obj not in self.start_objects:
                bpy.data.objects.remove(obj, do_unlink=True)
        for data in list(bpy.data.meshes):
            if data not in self.start_meshes and data.users == 0:
                bpy.data.meshes.remove(data)
        for collection in list(bpy.data.collections):
            if collection not in self.start_collections:
                bpy.data.collections.remove(collection)

    def cube(self, name, offset=0, size=2):
        data = bpy.data.meshes.new(name + "_Mesh")
        bm = bmesh.new()
        bmesh.ops.create_cube(bm, size=size)
        bm.to_mesh(data)
        bm.free()
        obj = bpy.data.objects.new(name, data)
        bpy.context.scene.collection.objects.link(obj)
        obj.location.x = offset
        self.objects.append(obj)
        bpy.context.view_layer.update()
        return obj

    def snapshot(self, obj):
        return {
            "vertices": [tuple(v.co) for v in obj.data.vertices],
            "faces": [tuple(p.vertices) for p in obj.data.polygons],
            "matrix": [list(row) for row in obj.matrix_world],
            "hide": obj.hide_get(),
            "materials": list(obj.data.materials),
        }

    def volume(self, obj):
        bm = bmesh.new()
        bm.from_mesh(obj.data)
        value = bm.calc_volume(signed=True)
        bm.free()
        return value

    def test_join_preserves_originals_transform_visibility_and_material_uv(self):
        first, second = self.cube("Assembly_A"), self.cube("Assembly_B", 1)
        for obj in (first, second):
            obj.data.uv_layers.new(name="UVMap")
            mat = bpy.data.materials.new(obj.name + "_Wax")
            obj.data.materials.append(mat)
        before = [self.snapshot(o) for o in (first, second)]
        first.select_set(True)
        bpy.context.view_layer.objects.active = first
        result = combine_objects(
            [first.name, second.name], mode="join", name="Joined_Test"
        )
        copy = bpy.data.objects[result["candidate_object"]]
        self.assertEqual(len(copy.data.vertices), 16)
        self.assertEqual(len(copy.data.materials), 2)
        self.assertIn("UVMap", copy.data.uv_layers)
        self.assertFalse(result["attribute_loss"])
        self.assertEqual(before, [self.snapshot(o) for o in (first, second)])
        self.assertIs(bpy.context.view_layer.objects.active, first)
        self.assertTrue(first.select_get())

    def test_exact_boolean_modes_have_expected_volume_and_preserve_originals(self):
        first, second = self.cube("Solid_A"), self.cube("Solid_B", 1)
        before = [self.snapshot(o) for o in (first, second)]
        for mode, volume in [("union", 12), ("difference", 4), ("intersection", 4)]:
            result = combine_objects(
                [first.name, second.name],
                mode=mode,
                geometry_only=True,
                name="Assembly_" + mode,
            )
            copy = bpy.data.objects[result["candidate_object"]]
            self.assertAlmostEqual(self.volume(copy), volume, places=4)
            self.assertTrue(result["attribute_loss"])
            self.assertTrue(result["diagnostics"]["is_closed"])
        self.assertEqual(before, [self.snapshot(o) for o in (first, second)])

    def test_interactions_uses_world_transform_and_reports_contacts_conservatively(
        self,
    ):
        first, second, far = (
            self.cube("Contact_A"),
            self.cube("Contact_B", 1),
            self.cube("Far", 10),
        )
        report = inspect_interactions([first.name, second.name, far.name])
        self.assertEqual(report["pair_count"], 3)
        overlap = next(
            p
            for p in report["pairs"]
            if p["first"] == first.name and p["second"] == second.name
        )
        self.assertGreater(overlap["surface_candidate_count"], 0)
        self.assertFalse(overlap["verified"])
        separated = next(p for p in report["pairs"] if p["second"] == far.name)
        self.assertEqual(separated["relation"], "separated_by_aabb")
        self.assertEqual(report["objects"][1]["bounds"]["max"][0], 2)
        limited = inspect_interactions([first.name, second.name, far.name], limit=1)
        self.assertTrue(limited["pairs_truncated"])

    def test_nested_containment_is_only_an_approximate_candidate(self):
        outer, inner = self.cube("Outer", size=4), self.cube("Inner", size=1)
        report = inspect_interactions([outer.name, inner.name])
        pair = report["pairs"][0]
        self.assertEqual(pair["surface_candidate_count"], 0)
        self.assertEqual(pair["relation"], "possible_nested_component")
        self.assertFalse(pair["containment"]["verified"])

    def test_boolean_attribute_optin_and_bad_operand_do_not_leave_objects(self):
        first, second = self.cube("Gate_A"), self.cube("Gate_B", 1)
        objects = set(bpy.data.objects)
        meshes = set(bpy.data.meshes)
        collections = set(bpy.data.collections)
        with self.assertRaisesRegex(ValueError, "geometry_only"):
            combine_objects([first.name, second.name], mode="union")
        bm = bmesh.new()
        bm.from_mesh(first.data)
        bm.faces.ensure_lookup_table()
        bmesh.ops.delete(bm, geom=[bm.faces[0]], context="FACES")
        bm.to_mesh(first.data)
        bm.free()
        with self.assertRaisesRegex(ValueError, "closed healthy"):
            combine_objects([first.name, second.name], mode="union", geometry_only=True)
        self.assertEqual(objects, set(bpy.data.objects))
        self.assertEqual(meshes, set(bpy.data.meshes))
        self.assertEqual(collections, set(bpy.data.collections))

    def test_incompatible_join_schemas_roll_back_temporaries(self):
        first, second = self.cube("Schema_A"), self.cube("Schema_B", 3)
        first.data.uv_layers.new(name="Only_A")
        objects = set(bpy.data.objects)
        meshes = set(bpy.data.meshes)
        collections = set(bpy.data.collections)
        with self.assertRaisesRegex(ValueError, "schemas differ"):
            combine_objects([first.name, second.name])
        self.assertEqual(objects, set(bpy.data.objects))
        self.assertEqual(meshes, set(bpy.data.meshes))
        self.assertEqual(collections, set(bpy.data.collections))


if __name__ == "__main__":
    result = unittest.TextTestRunner(verbosity=2).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(SceneOperationTests)
    )
    if not result.wasSuccessful():
        raise RuntimeError("Scene operation tests failed")
