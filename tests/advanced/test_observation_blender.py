"""Real CPU-render observation tests, run under Blender --background --factory-startup."""

from __future__ import annotations
import importlib.util
from pathlib import Path
import tempfile
import unittest

HAS_BPY = importlib.util.find_spec("bpy") is not None
if HAS_BPY:
    import bpy
    import bmesh
    import numpy as np
    from mesh_repair_advanced.observation import observe_object
    from mesh_repair_advanced.localization import locate_defects
    from mesh_repair_advanced.adapters.blender import from_object


@unittest.skipUnless(HAS_BPY, "requires Blender Python")
class ObservationBlenderTests(unittest.TestCase):
    def setUp(self):
        data = bpy.data.meshes.new("Observation_Test_Mesh")
        bm = bmesh.new()
        bmesh.ops.create_cube(bm, size=2)
        bm.to_mesh(data)
        bm.free()
        self.object = bpy.data.objects.new("Observation_Test_Cube", data)
        bpy.context.scene.collection.objects.link(self.object)
        self.object.location = (4, -2, 3)
        self.object.scale = (1, 2, 0.7)
        bpy.context.view_layer.update()

    def tearDown(self):
        data = self.object.data
        bpy.data.objects.remove(self.object, do_unlink=True)
        bpy.data.meshes.remove(data)

    def snapshot(self):
        scene = bpy.context.scene
        return {
            "scene": scene.name,
            "objects": sorted(bpy.data.objects.keys()),
            "meshes": sorted(bpy.data.meshes.keys()),
            "scenes": sorted(bpy.data.scenes.keys()),
            "cameras": sorted(bpy.data.cameras.keys()),
            "lights": sorted(bpy.data.lights.keys()),
            "worlds": sorted(bpy.data.worlds.keys()),
            "materials": sorted(bpy.data.materials.keys()),
            "camera": scene.camera.name if scene.camera else None,
            "resolution": (scene.render.resolution_x, scene.render.resolution_y),
            "engine": scene.render.engine,
            "vertices": [tuple(v.co) for v in self.object.data.vertices],
            "matrix": [list(row) for row in self.object.matrix_world],
            "hide": self.object.hide_get(),
        }

    def test_cpu_render_calibration_and_source_scene_restored(self):
        before = self.snapshot()
        with tempfile.TemporaryDirectory() as folder:
            result = observe_object(
                self.object, folder, views=["front"], resolution=32, samples=1
            )
            image = Path(result["images"][0]["path"])
            self.assertEqual(image.read_bytes()[:8], b"\x89PNG\r\n\x1a\n")
            loaded = bpy.data.images.load(str(image), check_existing=False)
            self.assertGreater(
                float(np.asarray(loaded.pixels[:]).reshape((-1, 4))[:, :3].std()), 0.01
            )
            bpy.data.images.remove(loaded)
            self.assertEqual(result["render_backend"], "Cycles CPU")
            self.assertEqual(len(result["images"][0]["camera"]["projection_matrix"]), 4)
            self.assertTrue((Path(result["output_dir"]) / "observation.json").is_file())
            duplicate = observe_object(
                self.object,
                folder,
                views=["front"],
                resolution=32,
                samples=1,
                reference_bounds=result["reference_bounds"],
            )
            self.assertNotEqual(result["output_dir"], duplicate["output_dir"])
            self.assertEqual(
                result["images"][0]["camera"], duplicate["images"][0]["camera"]
            )
        self.assertEqual(before, self.snapshot())

    def center_rgb(self, observation, view):
        image = next(item for item in observation["images"] if item["view"] == view)
        loaded = bpy.data.images.load(image["path"], check_existing=False)
        try:
            pixels = np.asarray(loaded.pixels[:]).reshape((32, 32, 4))
            return np.median(pixels[13:19, 13:19, :3], axis=(0, 1))
        finally:
            bpy.data.images.remove(loaded)

    def test_overlay_leaves_closed_unmaterialed_mesh_neutral(self):
        before = self.snapshot()
        with tempfile.TemporaryDirectory() as folder:
            result = observe_object(
                self.object,
                folder,
                views=["front"],
                resolution=32,
                samples=2,
                overlays=True,
            )
            self.assertEqual(result["overlays"]["highlighted_polygon_count"], 0)
            rgb = self.center_rgb(result, "front")
            self.assertGreater(rgb.min(), 0.01)
            self.assertLess(rgb.max(), 1.25 * rgb.min())
        self.assertEqual(before, self.snapshot())

    def test_overlay_renders_actual_diagnosed_faces_only_on_copy(self):
        bm = bmesh.new()
        bm.from_mesh(self.object.data)
        # Removing the bottom highlights the four side walls but leaves the top clean.
        bottom = min(bm.faces, key=lambda face: face.calc_center_median().z)
        bmesh.ops.delete(bm, geom=[bottom], context="FACES")
        bm.to_mesh(self.object.data)
        bm.free()
        bpy.context.view_layer.update()
        before = self.snapshot()
        with tempfile.TemporaryDirectory() as folder:
            result = observe_object(
                self.object,
                folder,
                views=["front", "top"],
                resolution=32,
                samples=2,
                overlays=True,
            )
            self.assertEqual(result["overlays"]["highlighted_polygon_count"], 4)
            front = self.center_rgb(result, "front")
            top = self.center_rgb(result, "top")
            self.assertGreater(front[0], 2 * front[1])
            self.assertGreater(top.min(), 0.01)
            self.assertLess(top.max(), 1.25 * top.min())
            self.assertEqual(len(self.object.data.materials), 0)
        self.assertEqual(before, self.snapshot())

    def test_intersection_localization_preserves_limited_coverage(self):
        mesh = from_object(self.object)
        report = locate_defects(mesh, backend="blender", limit=5)
        self.assertFalse(report["self_intersections"]["verified"])
        self.assertEqual(report["self_intersections"]["candidate_count"], 0)
        self.assertIsNotNone(report["self_intersections"]["limitations"])

    def test_invalid_render_input_does_not_create_scene_data(self):
        before = self.snapshot()
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(ValueError):
                observe_object(self.object, folder, views=["unknown"])
            with self.assertRaises(ValueError):
                observe_object(self.object, folder, resolution=4096)
            with self.assertRaises(ValueError):
                observe_object(
                    self.object,
                    folder,
                    reference_bounds={"min": [1, 1, 1], "max": [0, 0, 0]},
                )
            self.assertEqual(list(Path(folder).iterdir()), [])
        self.assertEqual(before, self.snapshot())


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(ObservationBlenderTests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if not result.wasSuccessful():
        raise RuntimeError("Observation Blender tests failed")
