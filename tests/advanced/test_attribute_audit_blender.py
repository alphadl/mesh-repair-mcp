import importlib.util
import unittest

from mesh_repair_advanced.runtime.attribute_audit import audit_attributes


@unittest.skipUnless(importlib.util.find_spec("bpy"), "requires Blender")
class AttributeAuditTests(unittest.TestCase):
    def setUp(self):
        import bpy

        data = bpy.data.meshes.new("Audit mesh")
        data.from_pydata(
            [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)], [], [(0, 1, 2), (0, 2, 3)]
        )
        data.update()
        self.addCleanup(bpy.data.meshes.remove, data)
        self.obj = bpy.data.objects.new("Panel", data)
        self.addCleanup(bpy.data.objects.remove, self.obj, do_unlink=True)
        bpy.context.scene.collection.objects.link(self.obj)
        self.layer = data.uv_layers.new(name="Paint")
        for loop in data.loops:
            self.layer.data[loop.index].uv = data.vertices[loop.vertex_index].co[:2]

    def test_continuous_corners_and_real_domains(self):
        data = self.obj.data
        data.color_attributes.new("Dye", "BYTE_COLOR", "CORNER")
        self.obj.vertex_groups.new(name="Left")
        self.obj.shape_key_add(name="Basis")
        self.layer = data.uv_layers["Paint"]
        before = [
            (loop.vertex_index, tuple(self.layer.data[loop.index].uv))
            for loop in data.loops
        ]
        result = audit_attributes(self.obj)
        chart = result["uv_layers"][0]
        self.assertEqual(chart["charts"], {"count": 1, "largest_face_counts": [2]})
        self.assertEqual(chart["discontinuous_manifold_edges"], 0)
        self.assertEqual(chart["counterclockwise_triangles"], 2)
        self.assertIn(
            {"name": "Dye", "type": "BYTE_COLOR", "domain": "CORNER"},
            result["color_attributes"]["items"],
        )
        self.assertEqual(result["shape_keys"]["items"], ["Basis"])
        self.assertEqual(result["vertex_groups"]["items"], ["Left"])
        self.assertEqual(result["boundary_edges"], 4)
        self.assertEqual(
            before,
            [
                (loop.vertex_index, tuple(self.layer.data[loop.index].uv))
                for loop in data.loops
            ],
        )

    def test_discontinuity_is_independent_of_authored_seam_flags(self):
        shared = next(e for e in self.obj.data.edges if set(e.vertices) == {0, 2})
        shared.use_seam = True
        self.assertEqual(
            audit_attributes(self.obj)["uv_layers"][0]["charts"]["count"], 1
        )
        second = self.obj.data.polygons[1]
        for corner in second.loop_indices:
            self.layer.data[corner].uv = (0, 0)
        report = audit_attributes(self.obj, max_charts=1)
        self.assertEqual(report["marked_seam_edges"], 1)
        chart = report["uv_layers"][0]
        self.assertEqual(chart["charts"], {"count": 2, "largest_face_counts": [1]})
        self.assertEqual(chart["discontinuous_manifold_edges"], 1)
        self.assertEqual(chart["degenerate_triangles"], 1)

    def test_worker_calls_read_only_audit_and_blender_honors_shell_policy(self):
        from mesh_repair_advanced.runtime.worker import execute_command
        from mesh_repair_advanced.backends.blender import BlenderBackend
        from test_shell_orientation import shells, signs

        result = execute_command(
            "audit_attributes", {"object_name": self.obj.name}, live=True
        )
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["result"]["object_name"], self.obj.name)
        mesh = shells([2, 1], inward={1})
        self.assertEqual(signs(BlenderBackend().apply(mesh, "orient", {})), [1, -1])
        self.assertEqual(
            signs(
                BlenderBackend().apply(mesh, "orient", {"shell_mode": "independent"})
            ),
            [1, 1],
        )

    def test_empty_mesh_and_invalid_request(self):
        self.obj.data.clear_geometry()
        result = audit_attributes(self.obj)
        self.assertEqual(result["triangles"], 0)
        with self.assertRaisesRegex(ValueError, "uv_tolerance"):
            audit_attributes(self.obj, uv_tolerance=float("nan"))
