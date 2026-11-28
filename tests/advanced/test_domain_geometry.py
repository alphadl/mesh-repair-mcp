import unittest

import numpy as np

from mesh_repair_advanced import MeshData, RepairSession
from mesh_repair_advanced.correspondence import polygon_flips
from mesh_repair_advanced.reconstruction import validate_voxel_size


class GeometryContracts(unittest.TestCase):
    def test_compaction_preserves_seam_and_face_order(self):
        # Vertex 4 is coincident with 1 but belongs to a separate face index.
        mesh = MeshData(
            [[9, 9, 9], [0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 0]],
            [[1, 2, 3], [4, 3, 2]],
        )
        session = RepairSession(mesh, backend="numpy")
        event = session.apply("remove_loose_geometry")
        self.assertEqual(event["status"], "accepted", event)
        np.testing.assert_array_equal(session.mesh.faces, [[0, 1, 2], [3, 2, 1]])
        np.testing.assert_array_equal(
            mesh.vertices[mesh.faces], session.mesh.vertices[session.mesh.faces]
        )
        self.assertEqual(len(mesh.vertices), 5)
        self.assertFalse(session.apply("remove_loose_geometry")["changed"])

    def test_partial_polygon_flip_breaks_corner_mapping(self):
        faces = [(0, 1, 2), (2, 3, 0)]
        self.assertIsNone(polygon_flips(faces, [(0, 2, 1), faces[1]], [0, 0]))
        self.assertEqual(polygon_flips(faces, [(0, 2, 1), (0, 3, 2)], [3, 3]), [3])

    def test_grid_budget_rejects_underflowing_cell_size(self):
        with self.assertRaisesRegex(ValueError, "grid budget"):
            validate_voxel_size(np.array([[0.0, 0.0, 0.0], [1.0, 1.0, 1.0]]), 1e-320)
