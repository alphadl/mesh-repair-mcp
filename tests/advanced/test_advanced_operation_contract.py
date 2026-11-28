"""Parameter/schema/dispatch contracts; geometry is tested inside real Blender."""

from copy import deepcopy
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np

from mesh_repair_advanced.models import MeshData
from mesh_repair_advanced.operations import (
    OPERATIONS,
    operation_specs,
    validate_operation,
)


VALID = {
    "delete_faces": {"region": {"face_indices": [0]}},
    "split_edges": {"edge_indices": [0]},
    "collapse_edges": {"edge_indices": [0]},
    "flip_edges": {"edge_indices": [0]},
    "bisect_plane": {"plane_co": [0, 0, 0], "plane_no": [0, 0, 1]},
    "bridge_boundaries": {"loop_a": [0, 1, 2], "loop_b": [3, 4, 5]},
    "stitch_boundaries": {
        "loop_a": [0, 1, 2],
        "loop_b": [3, 4, 5],
        "max_distance": 0.1,
    },
    "fill_patch": {"loop": [0, 1, 2]},
    "remesh_region": {"region": {"face_indices": [0]}, "target_edge_length": 0.2},
    "project_to_reference": {
        "region": {"vertex_indices": [0]},
        "reference_path": "/tmp/reference.npz",
        "max_distance": 0.1,
    },
    "repair_thin_walls": {
        "region": {"face_indices": [0]},
        "min_thickness": 0.2,
        "max_displacement": 0.1,
    },
}


class AdvancedOperationContractTests(unittest.TestCase):
    def schemas(self):
        return operation_specs(
            SimpleNamespace(name="blender", supported_actions=tuple(VALID))
        )

    def test_valid_minimal_arguments_and_no_implicit_default_mutation(self):
        for operation, parameters in VALID.items():
            with self.subTest(operation=operation):
                self.assertEqual(validate_operation(operation, parameters), parameters)

    def test_each_required_field_is_enforced(self):
        for operation, spec in self.schemas().items():
            for key in spec["parameters"]["required"]:
                parameters = deepcopy(VALID[operation])
                del parameters[key]
                with (
                    self.subTest(operation=operation, missing=key),
                    self.assertRaises(ValueError),
                ):
                    validate_operation(operation, parameters)

    def test_advanced_actions_reject_unknown_and_backend_specific_fields(self):
        for operation, parameters in VALID.items():
            for key, value in [
                ("unknown", 1),
                ("num_threads", 2),
                ("component_strategy", "area"),
            ]:
                with (
                    self.subTest(operation=operation, key=key),
                    self.assertRaises(ValueError),
                ):
                    validate_operation(operation, parameters | {key: value})
        with self.assertRaises(ValueError):
            validate_operation(
                "delete_faces", {"region": {"face_indices": [0]}, 1: "invalid"}
            )

    def test_json_schema_has_per_action_controls_and_actual_permissions(self):
        specs = self.schemas()
        self.assertEqual(set(specs), set(VALID))
        json.dumps(specs, allow_nan=False)
        for operation, spec in specs.items():
            schema = spec["parameters"]
            self.assertEqual(schema["type"], "object")
            self.assertFalse(schema["additionalProperties"])
            self.assertEqual(
                set(schema["properties"]), set(OPERATIONS[operation]["parameters"])
            )
            self.assertTrue(set(schema["required"]).issubset(schema["properties"]))
        self.assertEqual(specs["fill_patch"]["permission"], "allow_topology_change")
        self.assertEqual(specs["remesh_region"]["permission"], "allow_topology_change")
        for operation in ("project_to_reference", "repair_thin_walls"):
            self.assertEqual(specs[operation]["permission"], "allow_shape_edit")
        self.assertNotIn(
            "reference_path", specs["fill_patch"]["parameters"]["properties"]
        )
        self.assertEqual(
            specs["bisect_plane"]["parameters"]["properties"]["plane_no"]["maxItems"], 3
        )
        self.assertEqual(
            specs["split_edges"]["parameters"]["properties"]["edge_indices"]["items"][
                "type"
            ],
            "integer",
        )

    def test_schema_discloses_defaults_ranges_and_snapshot_fingerprint(self):
        specs = self.schemas()

        def control(operation, name):
            return specs[operation]["parameters"]["properties"][name]

        self.assertFalse(control("delete_faces", "remove_unused_vertices")["default"])
        self.assertEqual(control("fill_patch", "fair_iterations")["maximum"], 20)
        self.assertEqual(control("fill_patch", "fair_iterations")["minimum"], 0)
        self.assertEqual(control("remesh_region", "iterations")["maximum"], 5)
        self.assertTrue(control("remesh_region", "preserve_boundary")["default"])
        self.assertTrue(control("remesh_region", "project")["default"])
        self.assertEqual(
            control("remesh_region", "preserve_sharp_angle")["default"], 45
        )
        self.assertEqual(control("project_to_reference", "blend")["maximum"], 1)
        self.assertIn("fingerprint", control("delete_faces", "region")["properties"])

    def test_index_arrays_are_non_empty_unique_non_negative_strict_integers(self):
        for operation in ("split_edges", "collapse_edges", "flip_edges"):
            for value in ([], [True], [1.0], [-1], [0, 0], (0,), "0"):
                with (
                    self.subTest(operation=operation, value=value),
                    self.assertRaises(ValueError),
                ):
                    validate_operation(operation, {"edge_indices": value})

    def test_loop_order_and_pair_contracts(self):
        parameters = {"loop_a": [2, 0, 1], "loop_b": [5, 4, 3], "twist_offset": -2}
        self.assertEqual(
            validate_operation("bridge_boundaries", parameters), parameters
        )
        for operation in ("bridge_boundaries", "stitch_boundaries"):
            for overrides in (
                {"loop_a": [0, 1]},
                {"loop_a": [0, 1, 2, 0]},
                {"loop_b": [3, 4, 5, 6]},
                {"loop_b": [2, 3, 4]},
                {"loop_a": [False, 1, 2]},
                {"twist_offset": True},
                {"twist_offset": 1.5},
            ):
                with (
                    self.subTest(operation=operation, overrides=overrides),
                    self.assertRaises(ValueError),
                ):
                    validate_operation(operation, VALID[operation] | overrides)
        with self.assertRaises(ValueError):
            validate_operation("fill_patch", {"loop": [0, 1, 2, 0]})

    def test_region_selector_contents_are_validated_before_geometry(self):
        valid_regions = [
            {"face_indices": [0], "rings": 10, "fingerprint": "0" * 64},
            {"component": 0},
            {"vertex_indices": [1]},
            {"bounds": {"min": [-1, 0, 0], "max": [1, 2, 3]}},
        ]
        for region in valid_regions:
            self.assertEqual(
                validate_operation("delete_faces", {"region": region})["region"], region
            )
        invalid_regions = [
            {},
            {"face_indices": []},
            {"face_indices": [True]},
            {"face_indices": [-1]},
            {"component": True},
            {"component": 0, "face_indices": [0]},
            {"face_indices": [0], "rings": 11},
            {"face_indices": [0], "rings": False},
            {"face_indices": [0], "fingerprint": 1},
            {"face_indices": [0], "typo": 1},
            {"bounds": {"min": [0, 0, 0], "max": [-1, 1, 1]}},
            {"bounds": {"min": [False, 0, 0], "max": [1, 1, 1]}},
            {"bounds": {"min": [0, 0, float("inf")], "max": [1, 1, 1]}},
            {"bounds": {"min": [0, 0], "max": [1, 1, 1]}},
            {"bounds": {"min": [0, 0, 0], "max": [1, 1, 1], "typo": 1}},
        ]
        for region in invalid_regions:
            with self.subTest(region=region), self.assertRaises(ValueError):
                validate_operation("delete_faces", {"region": region})

    def test_boolean_controls_do_not_accept_integer_values(self):
        for operation, key in [
            ("delete_faces", "remove_unused_vertices"),
            ("bisect_plane", "clear_inner"),
            ("bisect_plane", "clear_outer"),
            ("remesh_region", "preserve_boundary"),
            ("remesh_region", "project"),
        ]:
            with (
                self.subTest(operation=operation, key=key),
                self.assertRaises(ValueError),
            ):
                validate_operation(operation, VALID[operation] | {key: 1})

    def test_plane_requires_finite_triples_nonzero_normal_and_consistent_sides(self):
        for overrides in (
            {"plane_co": [0, 0]},
            {"plane_co": [0, 0, float("nan")]},
            {"plane_no": [0, 0, 0]},
            {"plane_no": [0, False, 1]},
            {"plane_no": [0, 0, float("inf")]},
            {"clear_inner": True, "clear_outer": True},
        ):
            with self.subTest(overrides=overrides), self.assertRaises(ValueError):
                validate_operation("bisect_plane", VALID["bisect_plane"] | overrides)

    def test_lengths_angles_blend_and_iterations_are_bounded(self):
        positive_controls = [
            ("collapse_edges", "max_length"),
            ("stitch_boundaries", "max_distance"),
            ("remesh_region", "target_edge_length"),
            ("project_to_reference", "max_distance"),
            ("repair_thin_walls", "min_thickness"),
            ("repair_thin_walls", "max_displacement"),
        ]
        for operation, key in positive_controls:
            for value in (
                0,
                -1,
                True,
                float("nan"),
                float("inf"),
                float("-inf"),
                10**1000,
            ):
                with (
                    self.subTest(operation=operation, key=key, value=value),
                    self.assertRaises(ValueError),
                ):
                    validate_operation(operation, VALID[operation] | {key: value})
        for operation, key, invalid in [
            ("remesh_region", "iterations", [0, 6, True, 1.0]),
            ("fill_patch", "fair_iterations", [-1, 21, True, 0.5]),
            ("remesh_region", "preserve_sharp_angle", [0, 181, True, float("nan")]),
            ("project_to_reference", "blend", [0, 1.01, True, float("nan")]),
        ]:
            for value in invalid:
                with (
                    self.subTest(operation=operation, key=key, value=value),
                    self.assertRaises(ValueError),
                ):
                    validate_operation(operation, VALID[operation] | {key: value})
        self.assertEqual(
            validate_operation("fill_patch", {"loop": [0, 1, 2], "fair_iterations": 0})[
                "fair_iterations"
            ],
            0,
        )

    def test_reference_path_is_absolute_npz_but_validation_does_not_read_it(self):
        self.assertEqual(
            validate_operation("project_to_reference", VALID["project_to_reference"]),
            VALID["project_to_reference"],
        )
        for value in ("relative.npz", "/tmp/reference.obj", "/tmp/ref\x00.npz", "", 1):
            with self.subTest(value=value), self.assertRaises(ValueError):
                validate_operation(
                    "project_to_reference",
                    VALID["project_to_reference"] | {"reference_path": value},
                )

    def test_validated_parameters_and_schemas_are_independent_copies(self):
        parameters = deepcopy(VALID["delete_faces"])
        result = validate_operation("delete_faces", parameters)
        result["region"]["face_indices"].append(99)
        self.assertEqual(parameters, VALID["delete_faces"])
        specs = self.schemas()
        specs["fill_patch"]["parameters"]["required"].append("typo")
        specs["delete_faces"]["parameters"]["properties"]["region"][
            "properties"
        ].clear()
        self.assertNotIn("typo", self.schemas()["fill_patch"]["parameters"]["required"])
        self.assertIn(
            "face_indices",
            self.schemas()["delete_faces"]["parameters"]["properties"]["region"][
                "properties"
            ],
        )

    def test_blender_dispatch_delegates_every_advanced_action_after_validation(self):
        from mesh_repair_advanced.backends.blender import BlenderBackend
        from mesh_repair_advanced.backends import surgery, remeshing

        backend = BlenderBackend.__new__(BlenderBackend)
        mesh = MeshData(
            np.array([[0.0, 0, 0], [1, 0, 0], [0, 1, 0]]), np.array([[0, 1, 2]])
        )
        self.assertEqual(set(VALID), set(surgery.ACTIONS) | set(remeshing.ACTIONS))
        for module in (surgery, remeshing):
            self.assertTrue(set(module.ACTIONS).issubset(backend.supported_actions))
            for operation in module.ACTIONS:
                with (
                    self.subTest(operation=operation),
                    patch.object(module, "execute", return_value=mesh) as execute,
                ):
                    result = backend.apply(mesh, operation, VALID[operation])
                    self.assertIs(result, mesh)
                    execute.assert_called_once_with(mesh, operation, VALID[operation])
                with (
                    self.subTest(operation=operation, invalid=True),
                    patch.object(module, "execute") as execute,
                ):
                    with self.assertRaises(ValueError):
                        backend.apply(
                            mesh, operation, VALID[operation] | {"unknown": 1}
                        )
                    execute.assert_not_called()

    def test_legacy_clean_dispatch_and_backend_capabilities_are_preserved(self):
        from mesh_repair_advanced.backends.blender import BlenderBackend
        from mesh_repair_advanced.backends.numpy_backend import NumpyBackend

        backend = BlenderBackend.__new__(BlenderBackend)
        mesh = MeshData(
            np.array([[0.0, 0, 0], [1, 0, 0], [0, 1, 0]]), np.array([[0, 1, 2]])
        )
        result = backend.apply(mesh, "clean", {})
        self.assertEqual(mesh.fingerprint(), result.fingerprint())
        self.assertTrue(result.metadata["topology_preserved"])
        self.assertFalse(set(VALID) & set(operation_specs(NumpyBackend())))


if __name__ == "__main__":
    unittest.main()
