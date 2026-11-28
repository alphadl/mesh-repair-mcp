"""Actual Blender GLB seam normalization tests; no source user assets are used."""

from __future__ import annotations
import importlib.util
from pathlib import Path
import sys, tempfile, unittest

HAS_BPY = importlib.util.find_spec("bpy") is not None
if HAS_BPY:
    import bpy, bmesh, numpy as np
    from mesh_repair_advanced.runtime.seams import normalize_object_seams
    from mesh_repair_advanced.backends.numpy_backend import NumpyBackend
    from mesh_repair_advanced.adapters.blender import from_object


@unittest.skipUnless(HAS_BPY, "requires Blender GLB import/export")
class SeamNormalizationTests(unittest.TestCase):
    def setUp(self):
        self.old_objects = set(bpy.data.objects)
        self.old_meshes = set(bpy.data.meshes)
        self.old_materials = set(bpy.data.materials)
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        for obj in list(bpy.data.objects):
            if obj not in self.old_objects:
                bpy.data.objects.remove(obj, do_unlink=True)
        for data in list(bpy.data.meshes):
            if data not in self.old_meshes and data.users == 0:
                bpy.data.meshes.remove(data)
        for material in list(bpy.data.materials):
            if material not in self.old_materials and material.users == 0:
                bpy.data.materials.remove(material)
        self.tmp.cleanup()

    def cube(self):
        bm = bmesh.new()
        bmesh.ops.create_cube(bm, size=2)
        data = bpy.data.meshes.new("Seam_Test_Cube")
        bm.to_mesh(data)
        bm.free()
        obj = bpy.data.objects.new("Seam_Test_Cube", data)
        bpy.context.scene.collection.objects.link(obj)
        uv = data.uv_layers.new(name="SeamUV")
        for polygon in data.polygons:
            for index, loop in enumerate(polygon.loop_indices):
                uv.data[loop].uv = (
                    (index % 2) * 0.7 + polygon.index * 0.01,
                    (index // 2) * 0.8,
                )
            polygon.use_smooth = False
            polygon.material_index = polygon.index % 2
        for name, color in [
            ("Seam_Purple", (0.5, 0.3, 0.7, 1)),
            ("Seam_Cream", (0.9, 0.8, 0.5, 1)),
        ]:
            material = bpy.data.materials.new(name)
            material.diffuse_color = color
            data.materials.append(material)
        return obj

    def imported_cube(self):
        source = self.cube()
        for obj in bpy.context.selected_objects:
            obj.select_set(False)
        source.select_set(True)
        bpy.context.view_layer.objects.active = source
        path = Path(self.tmp.name) / "hard_cube.glb"
        bpy.ops.export_scene.gltf(
            filepath=str(path),
            export_format="GLB",
            use_selection=True,
            export_normals=True,
        )
        old = set(bpy.data.objects)
        bpy.ops.import_scene.gltf(filepath=str(path))
        imported = next(
            obj for obj in bpy.data.objects if obj not in old and obj.type == "MESH"
        )
        code = imported.data.attributes.new("SourceFace", "INT", "FACE")
        for polygon in imported.data.polygons:
            code.data[polygon.index].value = polygon.index
        return imported, path

    def corner_map(self, data):
        result = {}
        code = data.attributes["SourceFace"]
        for polygon in data.polygons:
            for loop in polygon.loop_indices:
                key = (
                    code.data[polygon.index].value,
                    tuple(data.vertices[data.loops[loop].vertex_index].co),
                )
                result[key] = {
                    "normal": tuple(data.corner_normals[loop].vector),
                    "uv": {
                        layer.name: tuple(layer.data[loop].uv)
                        for layer in data.uv_layers
                    },
                    "material": polygon.material_index,
                    "smooth": polygon.use_smooth,
                }
        return result

    def test_real_hard_glb_seams_normalize_to_one_closed_surface(self):
        obj, path = self.imported_cube()
        before_bytes = path.read_bytes()
        before = NumpyBackend().inspect(from_object(obj))
        self.assertEqual(before["num_components"], 6)
        report = normalize_object_seams(obj)
        self.assertTrue(report["normalized"])
        self.assertEqual(report["before"]["num_vertices"], 24)
        self.assertEqual(report["after"]["num_vertices"], 8)
        self.assertEqual(report["after"]["num_components"], 1)
        self.assertTrue(report["after"]["is_closed"])
        self.assertTrue(report["after"]["is_manifold"])
        self.assertEqual(len(obj.data.polygons), 12)
        self.assertEqual(path.read_bytes(), before_bytes)

    def test_uv_material_corner_normals_and_custom_face_data_survive(self):
        obj, _ = self.imported_cube()
        before = self.corner_map(obj.data)
        materials = list(obj.data.materials)
        names = list(obj.data.uv_layers.keys())
        report = normalize_object_seams(obj)
        after = self.corner_map(obj.data)
        self.assertEqual(before.keys(), after.keys())
        self.assertEqual(names, list(obj.data.uv_layers.keys()))
        self.assertEqual(materials, list(obj.data.materials))
        self.assertTrue(report["corner_normals_preserved"])
        for key, old in before.items():
            self.assertEqual(old["uv"], after[key]["uv"])
            self.assertEqual(old["material"], after[key]["material"])
            self.assertEqual(old["smooth"], after[key]["smooth"])
            np.testing.assert_allclose(
                old["normal"], after[key]["normal"], rtol=0, atol=2e-5
            )

    def test_shared_original_mesh_data_is_not_modified(self):
        obj, _ = self.imported_cube()
        source = obj.data
        corners = self.corner_map(source)
        positions = [tuple(v.co) for v in source.vertices]
        shadow = bpy.data.objects.new("Shared_Original_Keep", source)
        bpy.context.scene.collection.objects.link(shadow)
        normalize_object_seams(obj)
        self.assertIs(shadow.data, source)
        self.assertIsNot(obj.data, source)
        self.assertEqual(positions, [tuple(v.co) for v in source.vertices])
        self.assertEqual(corners, self.corner_map(source))

    def test_conflicting_point_attributes_refuse_without_data_mutation(self):
        obj, _ = self.imported_cube()
        data = obj.data
        attr = data.attributes.new("ConflictingPointColor", "FLOAT", "POINT")
        for i, element in enumerate(attr.data):
            element.value = i
        names = set(bpy.data.meshes)
        before = self.corner_map(data)
        with self.assertRaisesRegex(ValueError, "Conflicting merged point attribute"):
            normalize_object_seams(obj)
        self.assertIs(obj.data, data)
        self.assertEqual(set(bpy.data.meshes), names)
        self.assertEqual(before, self.corner_map(data))

    def test_face_deleting_weld_is_transactionally_refused(self):
        data = bpy.data.meshes.new("Duplicate_Triangles")
        data.from_pydata(
            [(0, 0, 0), (1, 0, 0), (0, 1, 0)] * 2, [], [(0, 1, 2), (3, 4, 5)]
        )
        obj = bpy.data.objects.new("Duplicate_Triangles", data)
        bpy.context.scene.collection.objects.link(obj)
        names = set(bpy.data.meshes)
        with self.assertRaisesRegex(ValueError, "delete or combine faces"):
            normalize_object_seams(obj)
        self.assertIs(obj.data, data)
        self.assertEqual(len(data.polygons), 2)
        self.assertEqual(len(data.vertices), 6)
        self.assertEqual(set(bpy.data.meshes), names)

    def test_late_nonmanifold_weld_failure_discards_copy_and_preserves_source(self):
        vertices = [
            (0, 0, 0),
            (1, 0, 0),
            (0, 1, 0),
            (0, 0, 1),
            (0, 0, 0),
            (1, 0, 0),
            (0, -1, 0),
            (0, 0, -1),
        ]
        faces = [(0, 2, 1), (0, 1, 3), (0, 3, 2), (1, 2, 3)]
        data = bpy.data.meshes.new("Touching_Solids")
        data.from_pydata(
            vertices, [], faces + [tuple(i + 4 for i in face) for face in faces]
        )
        obj = bpy.data.objects.new("Touching_Solids", data)
        bpy.context.scene.collection.objects.link(obj)
        names = set(bpy.data.meshes)
        original = [tuple(v.co) for v in data.vertices]
        with self.assertRaisesRegex(ValueError, "non_manifold"):
            normalize_object_seams(obj)
        self.assertIs(obj.data, data)
        self.assertEqual(original, [tuple(v.co) for v in data.vertices])
        self.assertEqual(set(bpy.data.meshes), names)

    def test_no_seam_object_is_exact_noop(self):
        obj = self.cube()
        data = obj.data
        report = normalize_object_seams(obj)
        self.assertFalse(report["normalized"])
        self.assertEqual(report["removed_vertices"], 0)
        self.assertIs(obj.data, data)

    def test_nearby_surfaces_are_not_exact_seams(self):
        data = bpy.data.meshes.new("NearSheets")
        vertices = [
            (0, 0, 0),
            (1, 0, 0),
            (0, 1, 0),
            (0, 0, 1e-7),
            (1, 0, 1e-7),
            (0, 1, 1e-7),
        ]
        data.from_pydata(vertices, [], [(0, 1, 2), (3, 4, 5)])
        obj = bpy.data.objects.new("NearSheets", data)
        bpy.context.scene.collection.objects.link(obj)
        result = normalize_object_seams(obj)
        self.assertFalse(result["normalized"])
        self.assertEqual(result["after"]["num_vertices"], 6)
        self.assertIs(obj.data, data)


if __name__ == "__main__":
    result = unittest.TextTestRunner(verbosity=2).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(SeamNormalizationTests)
    )
    if not result.wasSuccessful():
        raise SystemExit(1)
