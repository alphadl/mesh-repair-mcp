"""Real value-level Blender tests of retopology attribute correspondence."""

from __future__ import annotations

import importlib.util
import math
from pathlib import Path
import sys
import unittest

HAS_BPY = importlib.util.find_spec("bpy") is not None
if HAS_BPY:
    import bpy
    from mathutils import Euler, Matrix, Vector
    from mesh_repair_advanced.runtime.attribute_transfer import transfer_attributes


@unittest.skipUnless(HAS_BPY, "requires Blender Python")
class AttributeTransferTests(unittest.TestCase):
    def setUp(self):
        self.original_objects = set(bpy.data.objects)
        self.original_meshes = set(bpy.data.meshes)
        self.original_materials = set(bpy.data.materials)

    def tearDown(self):
        for obj in list(bpy.data.objects):
            if obj not in self.original_objects:
                bpy.data.objects.remove(obj, do_unlink=True)
        for mesh in list(bpy.data.meshes):
            if mesh not in self.original_meshes and mesh.users == 0:
                bpy.data.meshes.remove(mesh)
        for material in list(bpy.data.materials):
            if material not in self.original_materials and material.users == 0:
                bpy.data.materials.remove(material)

    def object(self, name, vertices, faces):
        data = bpy.data.meshes.new(name + "_Data")
        data.from_pydata(vertices, [], faces)
        data.update()
        obj = bpy.data.objects.new(name, data)
        bpy.context.scene.collection.objects.link(obj)
        return obj

    def fixture(self, transforms=False):
        source = self.object(
            "Transfer_Source",
            [(0, 0, 0), (1, 0, 0), (2, 0, 0), (0, 1, 0), (1, 1, 0), (2, 1, 0)],
            [(0, 1, 4, 3), (1, 2, 5, 4)],
        )
        for name in ("UV_A", "UV_B"):
            layer = source.data.uv_layers.new(name=name)
            for polygon in source.data.polygons:
                for loop in polygon.loop_indices:
                    co = source.data.vertices[source.data.loops[loop].vertex_index].co
                    # Deliberate UV seam on x=1: same position, different corners.
                    u = co.x + (9 if polygon.index == 1 else 0)
                    layer.data[loop].uv = (
                        (u, co.y) if name == "UV_A" else (u * 2, co.y * 3 + 4)
                    )
        source.data.uv_layers.active_index = 1
        for name in ("Transfer_Red", "Transfer_Blue"):
            source.data.materials.append(bpy.data.materials.new(name))
        source.data.polygons[0].material_index = 0
        source.data.polygons[1].material_index = 1
        for polygon in source.data.polygons:
            polygon.use_smooth = True
        source.data.normals_split_custom_set(
            [
                Vector((0, 0.4, 1)).normalized()
                if loop < 4
                else Vector((0.3, 0, 1)).normalized()
                for loop in range(8)
            ]
        )
        group = source.vertex_groups.new(name="Influence")
        for vertex in source.data.vertices:
            group.add([vertex.index], vertex.co.x / 2, "REPLACE")
        colors = source.data.color_attributes.new(
            name="AuthorColor", type="FLOAT_COLOR", domain="CORNER"
        )
        for element in colors.data:
            element.color = (1, 0.2, 0.3, 1)
        xs = [0, 0.5, 1, 1.5, 2]
        ys = [0, 0.5, 1]
        logical = [(x, y, 0) for y in ys for x in xs]
        faces = [
            (j * 5 + i, j * 5 + i + 1, (j + 1) * 5 + i + 1, (j + 1) * 5 + i)
            for j in range(2)
            for i in range(4)
        ]
        if transforms:
            source.matrix_world = (
                Matrix.Translation((4, -2, 3))
                @ Euler((0.3, 0.2, 0.5)).to_matrix().to_4x4()
                @ Matrix.Diagonal((1.5, 0.8, 2, 1))
            )
            target_matrix = (
                Matrix.Translation((-3, 4, 1))
                @ Euler((-0.2, 0.1, -0.4)).to_matrix().to_4x4()
                @ Matrix.Diagonal((0.6, 1.2, 1.5, 1))
            )
            converted = [
                target_matrix.inverted() @ source.matrix_world @ Vector(co)
                for co in logical
            ]
        else:
            target_matrix = Matrix.Identity(4)
            converted = logical
        target = self.object("Transfer_Target", converted, faces)
        target.matrix_world = target_matrix
        bpy.context.view_layer.update()
        return source, target, logical

    def snapshot(self, obj):
        data = obj.data
        return {
            "vertices": [tuple(v.co) for v in data.vertices],
            "faces": [tuple(p.vertices) for p in data.polygons],
            "uv": {u.name: [tuple(x.uv) for x in u.data] for u in data.uv_layers},
            "materials": [m.name if m else None for m in data.materials],
            "material_indices": [p.material_index for p in data.polygons],
            "normals": [tuple(n.vector) for n in data.corner_normals],
            "weights": [[(g.group, g.weight) for g in v.groups] for v in data.vertices],
            "groups": list(obj.vertex_groups.keys()),
            "matrix": [list(row) for row in obj.matrix_world],
            "colors": {
                a.name: {
                    "domain": a.domain,
                    "data_type": a.data_type,
                    "values": [tuple(x.color) for x in a.data],
                }
                for a in data.color_attributes
            },
            "shape_keys": None
            if not data.shape_keys
            else {
                k.name: [tuple(x.co) for x in k.data]
                for k in data.shape_keys.key_blocks
            },
        }

    def assert_vector(self, observed, expected, tolerance=4e-5):
        self.assertLess((Vector(observed) - Vector(expected)).length, tolerance)

    def test_uv_seams_multiple_layers_materials_weights_and_world_transforms(self):
        source, target, logical = self.fixture(transforms=True)
        source.data.uv_layers["UV_B"].active_render = True
        source_before, target_before = self.snapshot(source), self.snapshot(target)
        report = transfer_attributes(source, target, {"max_distance": 0.001})
        self.assertNotEqual(report["status"], "failed", report)
        result = bpy.data.objects[report["candidate_object"]]
        self.assertEqual(report["mapping"]["matched_vertices"], len(logical))
        self.assertEqual(list(result.data.uv_layers.keys()), ["UV_A", "UV_B"])
        self.assertEqual(result.data.uv_layers.active.name, "UV_B")
        self.assertTrue(result.data.uv_layers["UV_B"].active_render)
        self.assertEqual(
            [m.name for m in result.data.materials], ["Transfer_Red", "Transfer_Blue"]
        )
        src_normal_matrix = source.matrix_world.to_3x3().inverted().transposed()
        dst_normal_matrix = target.matrix_world.to_3x3().transposed()
        for polygon in result.data.polygons:
            center_x = sum(logical[i][0] for i in polygon.vertices) / len(
                polygon.vertices
            )
            right = center_x > 1
            self.assertEqual(polygon.material_index, int(right))
            source_normal = source.data.corner_normals[4 if right else 0].vector
            expected_normal = (
                dst_normal_matrix @ (src_normal_matrix @ source_normal).normalized()
            ).normalized()
            for loop in polygon.loop_indices:
                co = logical[result.data.loops[loop].vertex_index]
                u = co[0] + (9 if right else 0)
                self.assert_vector(
                    result.data.uv_layers["UV_A"].data[loop].uv, (u, co[1])
                )
                self.assert_vector(
                    result.data.uv_layers["UV_B"].data[loop].uv, (u * 2, co[1] * 3 + 4)
                )
                self.assert_vector(
                    result.data.corner_normals[loop].vector,
                    expected_normal,
                    tolerance=1e-4,
                )
        for index, co in enumerate(logical):
            self.assertAlmostEqual(
                result.vertex_groups["Influence"].weight(index), co[0] / 2, places=5
            )
        self.assertTrue(
            any("AuthorColor" in name for name in report["not_transferred"])
        )
        self.assertGreater(report["mapping"]["ambiguous_corners"], 0)
        self.assertEqual(source_before, self.snapshot(source))
        self.assertEqual(target_before, self.snapshot(target))
        self.assertEqual(target_before["vertices"], self.snapshot(result)["vertices"])

    def test_relative_shape_key_deltas_transformed_and_original_keys_preserved(self):
        source, target, logical = self.fixture(transforms=True)
        basis = source.shape_key_add(name="Basis")
        lift = source.shape_key_add(name="Lift")
        smile = source.shape_key_add(name="Smile")
        smile.relative_key = lift
        for i, v in enumerate(basis.data):
            lift.data[i].co = v.co + Vector((0, 0, 0.2 * v.co.x + 0.1 * v.co.y))
            smile.data[i].co = lift.data[i].co + Vector(
                (0.05 * v.co.x, 0, 0.1 * v.co.y)
            )
        target.shape_key_add(name="OriginalBasis")
        existing = target.shape_key_add(name="ExistingKey")
        existing.data[0].co.z += 0.2
        source_before, target_before = self.snapshot(source), self.snapshot(target)
        report = transfer_attributes(
            source, target, {"channels": ["shape_keys"], "max_distance": 0.001}
        )
        self.assertNotEqual(report["status"], "failed", report)
        result = bpy.data.objects[report["candidate_object"]]
        keys = result.data.shape_keys.key_blocks
        self.assertEqual(list(keys.keys()), ["Basis", "Lift", "Smile"])
        delta_matrix = (
            target.matrix_world.to_3x3().inverted() @ source.matrix_world.to_3x3()
        )
        for i, (x, y, _) in enumerate(logical):
            self.assert_vector(
                keys["Lift"].data[i].co - keys["Basis"].data[i].co,
                delta_matrix @ Vector((0, 0, 0.2 * x + 0.1 * y)),
            )
            self.assert_vector(
                keys["Smile"].data[i].co - keys["Lift"].data[i].co,
                delta_matrix @ Vector((0.05 * x, 0, 0.1 * y)),
            )
        self.assertEqual(keys["Smile"].relative_key.name, "Lift")
        self.assertEqual(keys["Lift"].value, 0)
        self.assertFalse(report["channels"]["shape_keys"]["animation_transferred"])
        self.assertEqual(source_before, self.snapshot(source))
        self.assertEqual(target_before, self.snapshot(target))

    def test_missing_source_channels_preserve_authored_target(self):
        mesh = [(0, 0, 0), (1, 0, 0), (0, 1, 0)]
        source = self.object("Empty channels", mesh, [(0, 1, 2)])
        target = self.object("Authored target", mesh, [(0, 1, 2)])
        uv = target.data.uv_layers.new(name="TargetUV")
        uv.data[0].uv = (0.37, 0.19)
        target.data.materials.append(bpy.data.materials.new("OriginalMaterial"))
        group = target.vertex_groups.new(name="Rig")
        group.add([0], 0.75, "REPLACE")
        target.shape_key_add(name="Basis")
        target.shape_key_add(name="Smile")
        target.data.color_attributes.new(
            name="Tint", type="FLOAT_COLOR", domain="POINT"
        )
        target.data.normals_split_custom_set([(0, 0.2, 0.98)] * 3)
        channels = [
            "uv",
            "materials",
            "normals",
            "vertex_groups",
            "shape_keys",
            "colors",
        ]
        report = transfer_attributes(source, target, {"channels": channels})
        self.assertNotEqual(report["status"], "failed", report)
        candidate = bpy.data.objects[report["candidate_object"]]
        for channel in channels:
            self.assertTrue(report["channels"][channel]["target_preserved"], channel)
            self.assertEqual(report["channels"][channel]["status"], "not_present")
        self.assertAlmostEqual(
            candidate.data.uv_layers["TargetUV"].data[0].uv.x, 0.37, places=5
        )
        self.assertAlmostEqual(candidate.vertex_groups["Rig"].weight(0), 0.75, places=5)
        self.assertEqual(
            candidate.data.materials[0].name, target.data.materials[0].name
        )
        self.assertIn("Smile", candidate.data.shape_keys.key_blocks)
        self.assertIn("Tint", candidate.data.color_attributes)
        self.assertTrue(candidate.data.has_custom_normals)
        before = set(bpy.data.objects)
        strict = transfer_attributes(
            source, target, {"channels": channels, "missing_source": "error"}
        )
        self.assertEqual(strict["status"], "failed", strict)
        self.assertEqual(set(bpy.data.objects), before)

    def test_merge_and_replace_choose_target_only_named_layers_on_copies(self):
        source, target, _ = self.fixture()
        target.data.uv_layers.new(name="TargetPaint")
        target.data.color_attributes.new(
            name="TargetTint", type="BYTE_COLOR", domain="CORNER"
        )
        group = target.vertex_groups.new(name="TargetRig")
        group.add([0], 0.8, "REPLACE")
        for mode, expected in (("merge", True), ("replace", False)):
            result = transfer_attributes(
                source,
                target,
                {
                    "channels": ["uv", "colors", "vertex_groups"],
                    "named_layer_mode": mode,
                },
            )
            self.assertNotEqual(result["status"], "failed", result)
            candidate = bpy.data.objects[result["candidate_object"]]
            self.assertEqual("TargetPaint" in candidate.data.uv_layers, expected)
            self.assertEqual("TargetTint" in candidate.data.color_attributes, expected)
            self.assertEqual("TargetRig" in candidate.vertex_groups, expected)
            self.assertIn("UV_A", candidate.data.uv_layers)
            self.assertIn("AuthorColor", candidate.data.color_attributes)
            self.assertIn("Influence", candidate.vertex_groups)
            if expected:
                self.assertAlmostEqual(
                    candidate.vertex_groups["TargetRig"].weight(0), 0.8, places=5
                )
        self.assertIn("TargetPaint", target.data.uv_layers)
        self.assertIn("TargetTint", target.data.color_attributes)
        self.assertIn("TargetRig", target.vertex_groups)

    def test_cross_chart_faces_are_reported_even_with_one_material(self):
        source = self.fixture()[0]
        for face in source.data.polygons:
            face.material_index = 0
        target = self.object(
            "AcrossUV", [(0.2, 0.2, 0), (1.8, 0.2, 0), (1.8, 0.8, 0)], [(0, 1, 2)]
        )
        report = transfer_attributes(
            source, target, {"channels": ["uv"], "max_distance": 0.01}
        )
        self.assertEqual(report["status"], "needs_review", report)
        mapping = report["mapping"]
        self.assertEqual(mapping["possible_cross_material_faces"], 0)
        self.assertEqual(mapping["possible_cross_uv_chart_faces"], 1)
        self.assertEqual(
            mapping["possible_cross_uv_chart_faces_by_layer"], {"UV_A": 1, "UV_B": 1}
        )

    def test_distance_coverage_unmatched_uv_preserved_and_keys_opt_in(self):
        source, target, _ = self.fixture()
        source.shape_key_add(name="Basis")
        source.shape_key_add(name="Lift")
        existing = target.data.uv_layers.new(name="UV_A")
        for element in existing.data:
            element.uv = (0.123, 0.456)
        target.location.z = 1
        bpy.context.view_layer.update()
        report = transfer_attributes(
            source, target, {"channels": ["uv"], "max_distance": 0.01}
        )
        self.assertEqual(report["status"], "needs_review", report)
        self.assertEqual(report["mapping"]["matched_vertices"], 0)
        self.assertEqual(report["channels"]["uv"]["coverage"], 0)
        result = bpy.data.objects[report["candidate_object"]]
        self.assertIsNone(result.data.shape_keys)
        self.assertIn("shape_keys", report["not_transferred"])
        for element in result.data.uv_layers["UV_A"].data:
            self.assert_vector(element.uv, (0.123, 0.456))
        self.assertEqual(report["geometry_modified"], False)

    def test_hard_failure_rolls_back_candidate_and_all_datablocks(self):
        source, target, _ = self.fixture()
        source.shape_key_add(name="Basis")
        source.shape_key_add(name="AbsoluteKey")
        source.data.shape_keys.use_relative = False
        objects, meshes, keys = (
            set(bpy.data.objects),
            set(bpy.data.meshes),
            set(bpy.data.shape_keys),
        )
        source_before, target_before = self.snapshot(source), self.snapshot(target)
        report = transfer_attributes(
            source, target, {"channels": ["uv", "shape_keys"], "max_distance": 0.01}
        )
        self.assertEqual(report["status"], "failed", report)
        self.assertIsNone(report["candidate_object"])
        self.assertEqual(report["channels"]["uv"]["status"], "rolled_back")
        self.assertEqual(objects, set(bpy.data.objects))
        self.assertEqual(meshes, set(bpy.data.meshes))
        self.assertEqual(keys, set(bpy.data.shape_keys))
        self.assertEqual(source_before, self.snapshot(source))
        self.assertEqual(target_before, self.snapshot(target))

    def test_strict_invalid_options_and_singular_transform(self):
        source, target, _ = self.fixture()
        objects = set(bpy.data.objects)
        for options in [
            {"channels": ["unknown"]},
            {"channels": ["uv", "UV"]},
            {"max_distance": float("nan")},
            {"max_distance": True},
            {"force": True},
        ]:
            self.assertEqual(
                transfer_attributes(source, target, options)["status"], "failed"
            )
        target.scale.x = 0
        bpy.context.view_layer.update()
        self.assertEqual(transfer_attributes(source, target)["status"], "failed")
        self.assertEqual(objects, set(bpy.data.objects))

    def test_coincident_independent_components_are_reported_ambiguous(self):
        source = self.object(
            "Repeated_Source",
            [
                (0, 0, 0),
                (1, 0, 0),
                (0, 1, 0),
                (0, 0, 0.000001),
                (1, 0, 0.000001),
                (0, 1, 0.000001),
            ],
            [(0, 1, 2), (3, 4, 5)],
        )
        target = self.object(
            "Repeated_Target",
            [(0.1, 0.1, 0.0000005), (0.4, 0.1, 0.0000005), (0.1, 0.4, 0.0000005)],
            [(0, 1, 2)],
        )
        report = transfer_attributes(
            source,
            target,
            {
                "channels": ["normals"],
                "max_distance": 0.01,
                "ambiguity_distance": 0.001,
            },
        )
        self.assertEqual(report["status"], "needs_review", report)
        self.assertEqual(report["mapping"]["source_connected_components"], 2)
        self.assertGreater(report["mapping"]["ambiguous_corners"], 0)

    def test_effective_object_material_override_is_copied(self):
        source, target, _ = self.fixture()
        override = bpy.data.materials.new("Object_Link_Override")
        source.material_slots[1].link = "OBJECT"
        source.material_slots[1].material = override
        target_material = bpy.data.materials.new("Old_Target_Override")
        target.data.materials.append(target_material)
        target.material_slots[0].link = "OBJECT"
        target.material_slots[0].material = target_material
        report = transfer_attributes(
            source, target, {"channels": ["materials"], "max_distance": 0.001}
        )
        self.assertNotEqual(report["status"], "failed", report)
        result = bpy.data.objects[report["candidate_object"]]
        self.assertIs(result.material_slots[1].material, override)
        self.assertTrue(all(slot.link == "DATA" for slot in result.material_slots))
        self.assertIs(target.material_slots[0].material, target_material)
        self.assertIs(source.material_slots[1].material, override)

    def test_shape_key_cycle_failure_removes_candidate_keys(self):
        source, target, _ = self.fixture()
        source.shape_key_add(name="Basis")
        first = source.shape_key_add(name="First")
        second = source.shape_key_add(name="Second")
        first.relative_key = second
        second.relative_key = first
        objects, meshes, keys = (
            set(bpy.data.objects),
            set(bpy.data.meshes),
            set(bpy.data.shape_keys),
        )
        report = transfer_attributes(
            source, target, {"channels": ["shape_keys"], "max_distance": 0.001}
        )
        self.assertEqual(report["status"], "failed", report)
        self.assertIn("cycle", report["error"]["message"])
        self.assertEqual(objects, set(bpy.data.objects))
        self.assertEqual(meshes, set(bpy.data.meshes))
        self.assertEqual(keys, set(bpy.data.shape_keys))

    def test_point_float_color_values_domain_type_and_target_replacement(self):
        source, target, logical = self.fixture(transforms=True)
        paint = source.data.color_attributes.new(
            name="PointPaint", type="FLOAT_COLOR", domain="POINT"
        )
        for vertex in source.data.vertices:
            x, y = vertex.co.x, vertex.co.y
            paint.data[vertex.index].color = (
                0.1 + 0.3 * x,
                0.2 + 0.2 * y,
                0.4 + 0.1 * x,
                0.8,
            )
        source.data.color_attributes.active_color_name = "PointPaint"
        source.data.color_attributes.render_color_index = (
            source.data.color_attributes.find("PointPaint")
        )
        target.data.color_attributes.new(
            name="PointPaint", type="BYTE_COLOR", domain="CORNER"
        )
        source_before, target_before = self.snapshot(source), self.snapshot(target)
        report = transfer_attributes(
            source, target, {"channels": ["colors"], "max_distance": 0.001}
        )
        self.assertNotEqual(report["status"], "failed", report)
        result = bpy.data.objects[report["candidate_object"]]
        observed = result.data.color_attributes["PointPaint"]
        self.assertEqual(
            (observed.domain, observed.data_type), ("POINT", "FLOAT_COLOR")
        )
        for index, (x, y, _) in enumerate(logical):
            self.assert_vector(
                observed.data[index].color,
                (0.1 + 0.3 * x, 0.2 + 0.2 * y, 0.4 + 0.1 * x, 0.8),
                tolerance=3e-5,
            )
        record = next(
            layer
            for layer in report["channels"]["colors"]["layers"]
            if layer["name"] == "PointPaint"
        )
        self.assertEqual(record["coverage"], 1)
        self.assertEqual(
            record["replaced_target_schema"],
            {"domain": "CORNER", "data_type": "BYTE_COLOR"},
        )
        self.assertEqual(result.data.color_attributes.active_color_name, "PointPaint")
        self.assertFalse(
            any(
                "PointPaint" in entry or "AuthorColor" in entry
                for entry in report["not_transferred"]
            )
        )
        self.assertEqual(source_before, self.snapshot(source))
        self.assertEqual(target_before, self.snapshot(target))

    def test_corner_byte_color_interpolated_values_and_color_seam_ambiguity(self):
        source, target, logical = self.fixture()
        for layer in list(source.data.uv_layers):
            source.data.uv_layers.remove(layer)
        source.data.materials.clear()
        for polygon in source.data.polygons:
            polygon.material_index = 0
        source.data.normals_split_custom_set([(0, 0, 1)] * len(source.data.loops))
        paint = source.data.color_attributes.new(
            name="CornerPaint", type="BYTE_COLOR", domain="CORNER"
        )
        corners = {}
        for polygon in source.data.polygons:
            corners[polygon.index] = {}
            for loop in polygon.loop_indices:
                co = source.data.vertices[source.data.loops[loop].vertex_index].co
                paint.data[loop].color = (
                    (0.15 + 0.1 * co.x)
                    if polygon.index == 0
                    else (0.6 + 0.1 * (co.x - 1)),
                    0.1 + 0.3 * co.y,
                    0.1 + 0.2 * co.x,
                    0.5 + 0.1 * co.x,
                )
                corners[polygon.index][(co.x, co.y)] = Vector(
                    tuple(paint.data[loop].color)
                )
        source_before, target_before = self.snapshot(source), self.snapshot(target)
        report = transfer_attributes(
            source, target, {"channels": ["colors"], "max_distance": 0.001}
        )
        self.assertEqual(report["status"], "needs_review", report)
        self.assertGreater(report["mapping"]["ambiguous_corners"], 0)
        result = bpy.data.objects[report["candidate_object"]]
        observed = result.data.color_attributes["CornerPaint"]
        self.assertEqual(
            (observed.domain, observed.data_type), ("CORNER", "BYTE_COLOR")
        )
        self.assertTrue(report["channels"]["colors"]["byte_color_quantized"])
        for polygon in result.data.polygons:
            side = int(
                sum(logical[i][0] for i in polygon.vertices) / len(polygon.vertices) > 1
            )
            for loop in polygon.loop_indices:
                x, y, _ = logical[result.data.loops[loop].vertex_index]
                fx = x - side
                expected = (
                    corners[side][(side, 0)] * (1 - fx) * (1 - y)
                    + corners[side][(side + 1, 0)] * fx * (1 - y)
                    + corners[side][(side, 1)] * (1 - fx) * y
                    + corners[side][(side + 1, 1)] * fx * y
                )
                self.assert_vector(observed.data[loop].color, expected, tolerance=0.01)
        self.assertEqual(source_before, self.snapshot(source))
        self.assertEqual(target_before, self.snapshot(target))

    def test_non_finite_source_uv_fails_without_candidate(self):
        source, target, _ = self.fixture()
        source.data.uv_layers["UV_A"].data[0].uv = (float("nan"), 0)
        self.assertTrue(math.isnan(source.data.uv_layers["UV_A"].data[0].uv.x))
        objects, meshes = set(bpy.data.objects), set(bpy.data.meshes)
        report = transfer_attributes(
            source, target, {"channels": ["uv"], "max_distance": 0.001}
        )
        self.assertEqual(report["status"], "failed", report)
        self.assertEqual(report["channels"]["uv"]["status"], "failed")
        self.assertIn("non-finite", report["channels"]["uv"]["error"])
        self.assertIsNone(report["candidate_object"])
        self.assertEqual(objects, set(bpy.data.objects))
        self.assertEqual(meshes, set(bpy.data.meshes))
        self.assertEqual(len(target.data.uv_layers), 0)
        self.assertTrue(math.isnan(source.data.uv_layers["UV_A"].data[0].uv.x))

    def test_non_finite_shape_key_coordinate_fails_without_candidate(self):
        source, target, _ = self.fixture()
        source.shape_key_add(name="Basis")
        key = source.shape_key_add(name="InvalidDelta")
        key.data[0].co.z = float("nan")
        self.assertTrue(math.isnan(key.data[0].co.z))
        objects, meshes, keys = (
            set(bpy.data.objects),
            set(bpy.data.meshes),
            set(bpy.data.shape_keys),
        )
        report = transfer_attributes(
            source, target, {"channels": ["shape_keys"], "max_distance": 0.001}
        )
        self.assertEqual(report["status"], "failed", report)
        self.assertEqual(report["channels"]["shape_keys"]["status"], "failed")
        self.assertIn("non-finite", report["error"]["message"])
        self.assertIsNone(report["candidate_object"])
        self.assertEqual(objects, set(bpy.data.objects))
        self.assertEqual(meshes, set(bpy.data.meshes))
        self.assertEqual(keys, set(bpy.data.shape_keys))
        self.assertIsNone(target.data.shape_keys)

    def test_unsupported_color_domain_and_non_finite_color_are_refused(self):
        source, target, _ = self.fixture()
        unsupported = source.data.attributes.new("FacePaint", "FLOAT_COLOR", "FACE")
        objects, meshes = set(bpy.data.objects), set(bpy.data.meshes)
        report = transfer_attributes(
            source, target, {"channels": ["colors"], "max_distance": 0.001}
        )
        self.assertEqual(report["status"], "failed", report)
        self.assertIn("domain FACE", report["channels"]["colors"]["error"])
        source.data.attributes.remove(unsupported)
        source.data.color_attributes["AuthorColor"].data[0].color = (
            float("nan"),
            0.2,
            0.3,
            1,
        )
        self.assertTrue(
            math.isnan(source.data.color_attributes["AuthorColor"].data[0].color[0])
        )
        report = transfer_attributes(
            source, target, {"channels": ["colors"], "max_distance": 0.001}
        )
        self.assertEqual(report["status"], "failed", report)
        self.assertIn("non-finite", report["channels"]["colors"]["error"])
        self.assertEqual(objects, set(bpy.data.objects))
        self.assertEqual(meshes, set(bpy.data.meshes))


if __name__ == "__main__":
    result = unittest.TextTestRunner(verbosity=2).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(AttributeTransferTests)
    )
    if not result.wasSuccessful():
        raise RuntimeError("Attribute transfer tests failed")
