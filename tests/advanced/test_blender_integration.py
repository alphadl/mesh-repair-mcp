"""Real Blender integration tests. Run with Blender --background --factory-startup.

No user scene or files are opened. Normal Python unittest discovery skips these.
"""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

HAS_BPY = importlib.util.find_spec("bpy") is not None
if HAS_BPY:
    import bpy
    import bmesh
    import numpy as np
    from mesh_repair_advanced.backends.blender import BlenderBackend
    from mesh_repair_advanced.adapters.blender import from_object, apply_to_object
    from mesh_repair_advanced.models import MeshData


@unittest.skipUnless(HAS_BPY, "requires Blender Python")
class BlenderIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.created = []

    def tearDown(self):
        for obj in self.created:
            if obj.name in bpy.data.objects:
                data = obj.data
                bpy.data.objects.remove(obj, do_unlink=True)
                if data.users == 0:
                    bpy.data.meshes.remove(data)

    def cube(self, *, inward=False):
        data = bpy.data.meshes.new("Repair_Test_Mesh")
        bm = bmesh.new()
        bmesh.ops.create_cube(bm, size=2)
        if inward:
            bmesh.ops.reverse_faces(bm, faces=list(bm.faces))
        bm.to_mesh(data)
        bm.free()
        obj = bpy.data.objects.new("Repair_Test_Cube", data)
        bpy.context.scene.collection.objects.link(obj)
        obj.location = (12, 3, -4)
        obj.scale = (2, 1, 0.5)
        self.created.append(obj)
        return obj

    def add_material_uv(self, obj):
        material = bpy.data.materials.get(
            "Repair_Test_Material"
        ) or bpy.data.materials.new("Repair_Test_Material")
        obj.data.materials.append(material)
        uv = obj.data.uv_layers.new(name="TestUV")
        for loop in obj.data.loops:
            uv.data[loop.index].uv = (loop.vertex_index / 10, loop.vertex_index / 20)
        return material

    def uv_by_face_vertex(self, data):
        uv = data.uv_layers["TestUV"]
        return [
            {data.loops[i].vertex_index: tuple(uv.data[i].uv) for i in p.loop_indices}
            for p in data.polygons
        ]

    def test_local_snapshot_and_coordinate_writeback_preserve_original_attributes(self):
        obj = self.cube()
        material = self.add_material_uv(obj)
        before = [tuple(v.co) for v in obj.data.vertices]
        matrix = obj.matrix_world.copy()
        mesh = from_object(obj)
        self.assertEqual(mesh.vertices.shape, (8, 3))
        self.assertEqual(mesh.faces.shape, (12, 3))
        self.assertEqual(
            mesh.metadata["blender_source"]["coordinate_space"], "object_local"
        )
        mesh.vertices = mesh.vertices + np.array([0.02, 0, 0])
        copy = apply_to_object(obj, mesh)
        self.created.append(copy)
        self.assertEqual(before, [tuple(v.co) for v in obj.data.vertices])
        self.assertEqual(copy.matrix_world, matrix)
        self.assertEqual(len(copy.data.polygons), 6)
        self.assertIs(copy.data.materials[0], material)
        self.assertEqual(
            self.uv_by_face_vertex(obj.data), self.uv_by_face_vertex(copy.data)
        )
        self.assertFalse(copy["repair_attribute_loss"])

    def test_linked_reflection_and_real_inward_faces_are_distinct(self):
        """Mirroring an instance must not change the winding of its shared mesh."""
        from mesh_repair_advanced.runtime.scene_ops import _world_mesh

        backend = BlenderBackend()
        for inward in (False, True):
            with self.subTest(inward=inward):
                source = self.cube(inward=inward)
                material = self.add_material_uv(source)
                shared = source.data
                mirror = source.copy()
                self.created.append(mirror)
                bpy.context.scene.collection.objects.link(mirror)
                mirror.scale.x *= -1
                bpy.context.view_layer.update()
                self.assertEqual(mirror.data, shared)
                matrix = mirror.matrix_world.copy()
                self.assertLess(matrix.determinant(), 0)
                source_matrix = source.matrix_world.copy()
                source_hash = from_object(source).fingerprint()
                original_uv = self.uv_by_face_vertex(shared)
                expected_world = [tuple(matrix @ v.co) for v in shared.vertices]

                local = from_object(mirror)
                world = _world_mesh(mirror)
                np.testing.assert_array_equal(world.vertices, expected_world)
                for mesh in (local, world):
                    self.assertEqual(backend.inspect(mesh)["inward_components"], int(inward))

                result = backend.apply(local, "orient", {})
                candidate = apply_to_object(mirror, result)
                self.created.append(candidate)
                bpy.context.view_layer.update()
                self.assertNotEqual(candidate.data, shared)
                self.assertEqual(candidate.matrix_world, matrix)
                repaired_world = _world_mesh(candidate)
                np.testing.assert_array_equal(repaired_world.vertices, expected_world)
                for mesh in (from_object(candidate), repaired_world):
                    self.assertEqual(backend.inspect(mesh)["inward_components"], 0)
                self.assertIs(candidate.data.materials[0], material)
                self.assertEqual(self.uv_by_face_vertex(candidate.data), original_uv)
                self.assertEqual(mirror.data, shared)
                self.assertEqual(source.data, shared)
                self.assertEqual(mirror.matrix_world, matrix)
                self.assertEqual(source.matrix_world, source_matrix)
                self.assertEqual(from_object(source).fingerprint(), source_hash)
                self.assertEqual(self.uv_by_face_vertex(shared), original_uv)

    def test_orientation_preserves_quad_uv_corner_correspondence(self):
        obj = self.cube(inward=True)
        self.add_material_uv(obj)
        before_faces = [tuple(p.vertices) for p in obj.data.polygons]
        before_uv = self.uv_by_face_vertex(obj.data)
        result = BlenderBackend().apply(from_object(obj), "orient", {})
        copy = apply_to_object(obj, result)
        self.created.append(copy)
        self.assertEqual(before_faces, [tuple(p.vertices) for p in obj.data.polygons])
        self.assertEqual(before_uv, self.uv_by_face_vertex(copy.data))
        bm = bmesh.new()
        bm.from_mesh(copy.data)
        self.assertGreater(bm.calc_volume(signed=True), 0)
        bm.free()

    def test_topology_change_requires_explicit_attribute_loss(self):
        obj = self.cube()
        self.add_material_uv(obj)
        result = from_object(obj)
        result.faces = result.faces[:-1]
        with self.assertRaisesRegex(ValueError, "geometry_only"):
            apply_to_object(obj, result)
        copy = apply_to_object(obj, result, geometry_only=True)
        self.created.append(copy)
        self.assertTrue(copy["repair_attribute_loss"])
        self.assertEqual(len(copy.data.uv_layers), 0)
        self.assertEqual(len(obj.data.uv_layers), 1)

    def test_explicit_lost_vertex_mapping_cannot_reuse_uvs(self):
        obj = self.cube()
        self.add_material_uv(obj)
        result = from_object(obj)
        # Even if counts/connectivity happen to match, a previous reindexing
        # operation can invalidate corner/vertex correspondence.
        result.metadata["source_topology_preserved"] = False
        with self.assertRaisesRegex(ValueError, "geometry_only"):
            apply_to_object(obj, result)

    def test_session_retains_limited_coverage_review(self):
        from mesh_repair_advanced import RepairSession

        obj = self.cube(inward=True)
        session = RepairSession(from_object(obj), backend="blender")
        event = session.apply("orient")
        self.assertEqual(event["status"], "accepted")
        result = session.result()
        self.assertEqual(result.status, "needs_review")
        self.assertTrue(
            any("limited coverage" in reason for reason in result.review_reasons)
        )
        copy = apply_to_object(obj, result.mesh)
        self.created.append(copy)
        self.assertEqual(len(copy.data.polygons), 6)

    def test_invalid_mutated_arrays_are_rejected_before_scene_write(self):
        obj = self.cube()
        result = from_object(obj)
        result.faces[0, 0] = len(result.vertices) + 10
        names = set(bpy.data.objects.keys())
        with self.assertRaisesRegex(ValueError, "outside"):
            apply_to_object(obj, result, geometry_only=True)
        self.assertEqual(set(bpy.data.objects.keys()), names)

    def test_stale_result_is_rejected(self):
        obj = self.cube()
        result = from_object(obj)
        obj.data.vertices[0].co.x += 0.1
        with self.assertRaisesRegex(ValueError, "changed after"):
            apply_to_object(obj, result)

    def test_evaluated_snapshot_bakes_modifiers_once(self):
        obj = self.cube()
        self.add_material_uv(obj)
        modifier = obj.modifiers.new("Subdivision", "SUBSURF")
        modifier.levels = 1
        bpy.context.view_layer.update()
        result = from_object(obj, evaluated=True)
        self.assertGreater(len(result.vertices), len(obj.data.vertices))
        copy = apply_to_object(obj, result)
        self.created.append(copy)
        self.assertEqual(len(copy.modifiers), 0)
        self.assertEqual(len(obj.modifiers), 1)
        self.assertEqual(len(copy.data.vertices), len(result.vertices))
        self.assertEqual(len(copy.data.uv_layers), 1)

    def test_bvh_report_is_explicitly_not_exact_certification(self):
        mesh = MeshData(
            vertices=np.array(
                [
                    [-1, -1, 0],
                    [1, -1, 0],
                    [0, 1, 0],
                    [0, -0.5, -1],
                    [0, -0.5, 1],
                    [0, 0.5, 0],
                ],
                dtype=float,
            ),
            faces=np.array([[0, 1, 2], [3, 4, 5]], dtype=np.int64),
        )
        report = BlenderBackend().inspect(mesh)
        self.assertTrue(report["self_intersection"])
        self.assertFalse(report["self_intersection_verified"])
        before = mesh.vertices.copy()
        candidate = BlenderBackend().apply(
            mesh, "fix_self_intersections", {"max_rounds": 2}
        )
        np.testing.assert_array_equal(mesh.vertices, before)
        np.testing.assert_array_equal(candidate.faces, mesh.faces)
        self.assertLessEqual(len(candidate.metadata["blender_operation"]["rounds"]), 3)
        self.assertTrue(np.isfinite(candidate.vertices).all())

    def test_voxel_requires_explicit_resolution_and_leaves_scene_intact(self):
        obj = self.cube()
        mesh = from_object(obj)
        backend = BlenderBackend()
        with self.assertRaisesRegex(ValueError, "voxel_size"):
            backend.apply(mesh, "voxel_remesh", {})
        object_names = set(bpy.data.objects.keys())
        result = backend.apply(mesh, "voxel_remesh", {"voxel_size": 0.25})
        self.assertEqual(set(bpy.data.objects.keys()), object_names)
        self.assertGreater(len(result.faces), 0)
        self.assertTrue(backend.inspect(result)["is_closed"])
        np.testing.assert_array_equal(mesh.vertices, from_object(obj).vertices)

    def test_invalid_parameters_do_not_mutate_scene(self):
        obj = self.cube()
        mesh = from_object(obj)
        backend = BlenderBackend()
        for parameters in (
            {"strength": float("nan")},
            {"max_rounds": True},
            {"iterations": 0},
            {"arbitrary": 1},
        ):
            with self.assertRaises(ValueError):
                backend.apply(mesh, "fix_self_intersections", parameters)


if __name__ == "__main__":
    result = unittest.TextTestRunner(verbosity=2).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(BlenderIntegrationTests)
    )
    if not result.wasSuccessful():
        raise SystemExit(1)
