"""Real CDT geometry regressions; intersection cutting is not solid repair."""

from __future__ import annotations

from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import sys
import unittest

HAS_BPY = importlib.util.find_spec("bpy") is not None
if HAS_BPY:
    import bpy
    import numpy as np
    from mesh_repair_advanced.models import MeshData
    from mesh_repair_advanced.backends.blender import BlenderBackend
    from mesh_repair_advanced.backends.intersection_cut import execute
    from mesh_repair_advanced.operations import operation_specs, validate_operation
    from mesh_repair_advanced.verification import triangle_intersections


@unittest.skipUnless(HAS_BPY, "requires real Blender mathutils CDT")
class IntersectionCutTests(unittest.TestCase):
    def setUp(self):
        self.objects = set(bpy.data.objects)
        self.meshes = set(bpy.data.meshes)

    def tearDown(self):
        self.assertEqual(set(bpy.data.objects), self.objects)
        self.assertEqual(set(bpy.data.meshes), self.meshes)

    def crossing(self):
        return MeshData(
            np.array(
                [
                    [-2.0, -2, 0],
                    [2, -2, 0],
                    [0, 2, 0],
                    [-1, 0, -1],
                    [1, 0, -1],
                    [0, 0, 1],
                ]
            ),
            np.array([[0, 1, 2], [3, 4, 5]]),
            {"label": "untouched input"},
        )

    def source_map(self, result):
        mapping = result.metadata["blender_operation"]["source_face_mapping"]
        self.assertEqual(
            result.metadata["blender_operation"]["source_face_mapping_range_ends"],
            "exclusive",
        )
        ids = np.full(len(result.faces), -1, dtype=int)
        for record in mapping:
            output = range(record["output_start"], record["output_stop"])
            if record["kind"] == "identity_run":
                self.assertEqual(
                    len(output), record["source_stop"] - record["source_start"]
                )
                ids[list(output)] = list(
                    range(record["source_start"], record["source_stop"])
                )
            else:
                self.assertEqual(record["source_stop"], record["source_start"] + 1)
                ids[list(output)] = record["source_start"]
        self.assertTrue(np.all(ids >= 0))
        return ids

    def assert_surface_and_curves(self, source, result):
        ids = self.source_map(result)
        diagonal = np.linalg.norm(np.ptp(source.vertices, axis=0))
        epsilon = result.metadata["blender_operation"]["absolute_tolerance"]
        for face_index, face in enumerate(source.faces):
            original = source.vertices[face]
            original_normal = np.cross(
                original[1] - original[0], original[2] - original[0]
            )
            original_area = np.linalg.norm(original_normal) / 2
            original_normal /= np.linalg.norm(original_normal)
            triangles = result.vertices[result.faces[ids == face_index]]
            normals = np.cross(
                triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0]
            )
            self.assertTrue(np.all(normals @ original_normal > 0))
            self.assertAlmostEqual(
                float(np.linalg.norm(normals, axis=1).sum()) / (2 * original_area),
                1,
                places=8,
            )
            self.assertLessEqual(
                float(np.abs((triangles - original[0]) @ original_normal).max()),
                epsilon * 8,
            )
        edges = {
            tuple(sorted((int(face[i]), int(face[(i + 1) % 3]))))
            for face in result.faces
            for i in range(3)
        }
        for curve in result.metadata["blender_operation"]["intersection_curves"]:
            self.assertEqual(len(curve["sheets"]), 2)
            first, second = np.asarray(curve["points"])
            direction = second - first
            for sheet in curve["sheets"]:
                self.assertGreaterEqual(len(sheet["vertex_indices"]), 2)
                for a, b in sheet["edges"]:
                    self.assertIn(tuple(sorted((a, b))), edges)
                np.testing.assert_allclose(
                    result.vertices[sheet["vertex_indices"][0]],
                    first,
                    rtol=0,
                    atol=epsilon * 8,
                )
                np.testing.assert_allclose(
                    result.vertices[sheet["vertex_indices"][-1]],
                    second,
                    rtol=0,
                    atol=epsilon * 8,
                )
                for index in sheet["vertex_indices"]:
                    distance = np.linalg.norm(
                        np.cross(result.vertices[index] - first, direction)
                    ) / np.linalg.norm(direction)
                    self.assertLessEqual(distance, epsilon * 8)
            # Coincident curves remain separate sheets: there is no silent weld.
            self.assertFalse(
                set(curve["sheets"][0]["vertex_indices"])
                & set(curve["sheets"][1]["vertex_indices"])
            )
        self.assertAlmostEqual(
            result.metadata["blender_operation"]["relative_tolerance"] * diagonal,
            epsilon,
        )

    def test_crossing_preserves_surface_orientation_and_creates_explicit_edges(self):
        source = self.crossing()
        fingerprint = source.fingerprint()
        metadata = deepcopy(source.metadata)
        result = execute(source, "cut_intersections", {})
        self.assertGreater(len(result.faces), len(source.faces))
        self.assertEqual(
            len(result.metadata["blender_operation"]["intersection_curves"]), 1
        )
        self.assertEqual(
            result.metadata["blender_operation"]["changed_source_face_indices"], [0, 1]
        )
        self.assertFalse(result.metadata["topology_preserved"])
        self.assert_surface_and_curves(source, result)
        np.testing.assert_array_equal(
            result.vertices[: len(source.vertices)], source.vertices
        )
        self.assertEqual(source.fingerprint(), fingerprint)
        self.assertEqual(source.metadata, metadata)
        self.assertIn(
            "No volume or manifold repair",
            result.metadata["blender_operation"]["remaining_topology_warning"],
        )
        json.dumps(result.metadata, allow_nan=False)

    def test_reversed_source_face_retains_its_original_orientation(self):
        source = self.crossing()
        source.faces[0] = source.faces[0, [0, 2, 1]]
        result = execute(source, "cut_intersections", {})
        self.assert_surface_and_curves(source, result)

    def test_multiple_cut_lines_cross_inside_each_original_triangle(self):
        source = self.crossing()
        source = MeshData(
            np.vstack(
                [source.vertices, [[0.25, -0.7, -1], [0.25, 0.7, -1], [0.25, 0, 1]]]
            ),
            np.vstack([source.faces, [[6, 7, 8]]]),
        )
        result = execute(source, "cut_intersections", {})
        self.assertEqual(
            len(result.metadata["blender_operation"]["intersection_curves"]), 3
        )
        self.assert_surface_and_curves(source, result)
        self.assertTrue(
            any(
                len(sheet["vertex_indices"]) > 2
                for curve in result.metadata["blender_operation"]["intersection_curves"]
                for sheet in curve["sheets"]
            )
        )

    def test_normal_shared_edge_is_no_op(self):
        source = MeshData(
            np.array([[0.0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]]),
            np.array([[0, 1, 2], [0, 2, 3]]),
        )
        result = execute(source, "cut_intersections", {})
        self.assertEqual(result.fingerprint(), source.fingerprint())
        self.assertTrue(result.metadata["topology_preserved"])
        self.assertEqual(
            result.metadata["blender_operation"]["intersection_curves"], []
        )
        self.assertEqual(
            len(result.metadata["blender_operation"]["source_face_mapping"]), 1
        )

    def test_shared_vertex_and_separate_index_point_contacts_are_no_op(self):
        vertices = np.array([[0.0, 0, 0], [1, 0, 0], [0, 1, 0], [-1, 0, 1], [0, -1, 1]])
        shared = MeshData(vertices, np.array([[0, 1, 2], [0, 3, 4]]))
        duplicate = MeshData(
            np.vstack([vertices, vertices[0]]), np.array([[0, 1, 2], [5, 3, 4]])
        )
        for source in (shared, duplicate):
            with self.subTest(shared_indices=source is shared):
                result = execute(source, "cut_intersections", {})
                self.assertEqual(result.fingerprint(), source.fingerprint())
                self.assertEqual(
                    result.metadata["blender_operation"]["intersection_curves"], []
                )

    def test_coplanar_overlap_is_rejected_without_input_mutation(self):
        source = MeshData(
            np.array(
                [
                    [0.0, 0, 0],
                    [2, 0, 0],
                    [0, 2, 0],
                    [0.2, 0.2, 0],
                    [1, 0.2, 0],
                    [0.2, 1, 0],
                ]
            ),
            np.array([[0, 1, 2], [3, 4, 5]]),
        )
        fingerprint = source.fingerprint()
        metadata = deepcopy(source.metadata)
        with self.assertRaisesRegex(ValueError, "coplanar"):
            execute(source, "cut_intersections", {})
        self.assertEqual(source.fingerprint(), fingerprint)
        self.assertEqual(source.metadata, metadata)

    def test_degenerate_triangle_is_rejected(self):
        source = self.crossing()
        source.faces = np.vstack([source.faces, [[0, 0, 1]]])
        fingerprint = source.fingerprint()
        with self.assertRaisesRegex(ValueError, "degenerate"):
            execute(source, "cut_intersections", {})
        self.assertEqual(source.fingerprint(), fingerprint)

    def test_pair_and_test_budget_truncation_are_rejected(self):
        source = self.crossing()
        source = MeshData(
            np.vstack(
                [source.vertices, [[0.25, -0.7, -1], [0.25, 0.7, -1], [0.25, 0, 1]]]
            ),
            np.vstack([source.faces, [[6, 7, 8]]]),
        )
        fingerprint = source.fingerprint()
        for parameters in ({"max_pairs": 1}, {"max_tests": 1}):
            with (
                self.subTest(parameters=parameters),
                self.assertRaisesRegex(ValueError, "budget|truncated"),
            ):
                execute(source, "cut_intersections", parameters)
            self.assertEqual(source.fingerprint(), fingerprint)

    def connected_square(self, cutter_start=-1.0):
        vertices = [
            [-1, -1, 0],
            [1, -1, 0],
            [1, 1, 0],
            [-1, 1, 0],
            [cutter_start, 0, -1],
            [1, 0, -1],
            [0, 0, 1],
        ]
        return MeshData(vertices, [[0, 1, 2], [0, 2, 3], [4, 5, 6]])

    def assert_shared_diagonal(self, source, result, expected_positions):
        meta = result.metadata["blender_operation"]
        record = next(
            r
            for r in meta["split_source_edges"]
            if r["source_vertex_indices"] == [0, 2]
        )
        self.assertEqual(record["incident_source_face_indices"], [0, 1])
        ids = record["new_vertex_indices"]
        np.testing.assert_allclose(result.vertices[ids], expected_positions, atol=1e-12)
        owners = self.source_map(result)
        chain = [0, *ids, 2]
        for a, b in zip(chain, chain[1:]):
            edge_owners = [
                owners[i]
                for i, face in enumerate(result.faces)
                if a in face and b in face
            ]
            self.assertCountEqual(edge_owners, [0, 1])
        for face in result.faces:
            self.assertFalse(0 in face and 2 in face)
        self.assert_surface_and_curves(source, result)
        return ids

    def test_adjacent_face_with_unsplit_shared_edge_keeps_original_indices(self):
        source = self.crossing()
        source = MeshData(
            np.vstack([source.vertices, [[0.0, -3, 0]]]),
            np.vstack([source.faces, [[0, 6, 1]]]),
        )
        fingerprint = source.fingerprint()
        result = execute(source, "cut_intersections", {})
        self.assertEqual(
            result.metadata["blender_operation"]["changed_source_face_indices"], [0, 1]
        )
        np.testing.assert_array_equal(
            result.faces[self.source_map(result) == 2], [[0, 6, 1]]
        )
        self.assert_surface_and_curves(source, result)
        self.assertEqual(source.fingerprint(), fingerprint)

    def test_crossing_through_neighboring_triangles_preserves_separate_sheets(self):
        source = self.connected_square()
        result = execute(source, "cut_intersections", {})
        (shared,) = self.assert_shared_diagonal(source, result, [[0, 0, 0]])
        meta = result.metadata["blender_operation"]
        self.assertEqual(meta["changed_source_face_indices"], [0, 1, 2])
        self.assertEqual(meta["propagated_source_face_indices"], [])
        self.assertEqual(len(meta["intersection_curves"]), 2)
        paths = [p for curve in meta["intersection_curves"] for p in curve["sheets"]]
        cutter = [
            set(p["vertex_indices"]) for p in paths if p["source_face_index"] == 2
        ]
        (other,) = cutter[0] & cutter[1]
        self.assertNotEqual(shared, other)
        np.testing.assert_allclose(
            result.vertices[shared], result.vertices[other], atol=1e-12
        )
        self.assertTrue(
            all(
                shared in p["vertex_indices"]
                for p in paths
                if p["source_face_index"] < 2
            )
        )

    def test_endpoint_propagates_to_neighbor_without_crossing_its_interior(self):
        source = self.connected_square(cutter_start=0.0)
        fingerprint = source.fingerprint()
        result = execute(source, "cut_intersections", {})
        self.assert_shared_diagonal(source, result, [[0, 0, 0]])
        meta = result.metadata["blender_operation"]
        self.assertEqual(meta["propagated_source_face_indices"], [1])
        self.assertEqual(meta["intersection_curves"][0]["source_face_indices"], [0, 2])
        self.assertEqual(len(result.faces[self.source_map(result) == 1]), 2)
        self.assertEqual(source.fingerprint(), fingerprint)

    def test_two_curves_share_a_conforming_ordered_edge_chain(self):
        mesh = self.connected_square()
        cutters = mesh.vertices[4:]
        vertices = np.vstack(
            [mesh.vertices[:4], cutters + [0, -0.3, 0], cutters + [0, 0.3, 0]]
        )
        source = MeshData(vertices, np.vstack([mesh.faces, [7, 8, 9]]))
        result = execute(source, "cut_intersections", {})
        self.assert_shared_diagonal(source, result, [[-0.3, -0.3, 0], [0.3, 0.3, 0]])

    def test_propagation_rejects_irregular_manifold_incidence_and_winding(self):
        mesh = self.connected_square()
        flipped = mesh.copy()
        flipped.faces[1] = flipped.faces[1, ::-1]
        extra_face = MeshData(
            np.vstack([mesh.vertices, [-2, 2, 1]]), np.vstack([mesh.faces, [2, 0, 7]])
        )
        for source in [flipped, extra_face]:
            with self.subTest(faces=source.faces.tolist()):
                fingerprint = source.fingerprint()
                with self.assertRaisesRegex(ValueError, "manifold source edge"):
                    execute(source, "cut_intersections", {})
                self.assertEqual(source.fingerprint(), fingerprint)

    def test_geometric_adjacency_with_duplicate_vertex_ids_is_also_rejected(self):
        source = self.crossing()
        source = MeshData(
            np.vstack(
                [
                    source.vertices,
                    [source.vertices[0], [0.0, -3, 0], source.vertices[1]],
                ]
            ),
            np.vstack([source.faces, [[6, 7, 8]]]),
        )
        with self.assertRaisesRegex(ValueError, "touches|propagation"):
            execute(source, "cut_intersections", {})

    def test_relative_tolerance_and_original_corners_across_scales(self):
        for scale, translation in [
            (1e-6, np.zeros(3)),
            (1, np.array([1e6 + 0.123456789, 0, 0])),
            (1e6, np.zeros(3)),
        ]:
            with self.subTest(scale=scale):
                source = self.crossing()
                source.vertices = source.vertices * scale + translation
                result = execute(source, "cut_intersections", {})
                np.testing.assert_array_equal(
                    result.vertices[: len(source.vertices)], source.vertices
                )
                self.assert_surface_and_curves(source, result)

    def test_unresolvable_world_coordinate_precision_is_rejected(self):
        source = self.crossing()
        source.vertices = source.vertices * 1e-6 + np.array([1e6, 0, 0])
        with self.assertRaisesRegex(ValueError, "precision|rescale"):
            execute(source, "cut_intersections", {})

    def test_backend_dispatch_and_strict_actual_schema(self):
        backend = BlenderBackend()
        self.assertIn("cut_intersections", backend.supported_actions)
        schema = operation_specs(backend)["cut_intersections"]["parameters"]
        self.assertFalse(schema["additionalProperties"])
        self.assertEqual(
            set(schema["properties"]), {"tolerance", "max_pairs", "max_tests"}
        )
        self.assertEqual(schema["properties"]["max_pairs"]["maximum"], 1000)
        self.assertEqual(schema["properties"]["max_tests"]["maximum"], 2_000_000)
        self.assertIn("relative", schema["properties"]["tolerance"]["description"])
        for parameters in (
            {"tolerance": True},
            {"tolerance": 0},
            {"tolerance": float("nan")},
            {"max_pairs": False},
            {"max_pairs": 1001},
            {"max_tests": 2_000_001},
            {"max_tests": 1.5},
            {"region": {"face_indices": [0]}},
            {"unknown": 1},
        ):
            with self.subTest(parameters=parameters), self.assertRaises(ValueError):
                validate_operation("cut_intersections", parameters)
        result = backend.apply(self.crossing(), "cut_intersections", {})
        self.assertEqual(
            result.metadata["blender_operation"]["name"], "cut_intersections"
        )

    def test_explicit_cut_does_not_claim_original_surface_intersection_is_removed(self):
        source = self.crossing()
        result = execute(source, "cut_intersections", {})
        report = triangle_intersections(result, max_pairs=1000, max_tests=10000)
        self.assertGreater(report["candidate_count"], 0)
        self.assertIn(
            "original surface intersection remains",
            result.metadata["blender_operation"]["remaining_topology_warning"],
        )


if __name__ == "__main__":
    result = unittest.TextTestRunner(verbosity=2).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(IntersectionCutTests)
    )
    if not result.wasSuccessful():
        raise SystemExit(1)
