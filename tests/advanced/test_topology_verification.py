"""Topology constraints distinguish a through-bore from two blind recesses."""

import unittest

import numpy as np

from mesh_repair_advanced.models import MeshData
from mesh_repair_advanced.verification import verify_mesh


def collar(blocked=False):
    """Square rings along a sleeve's outer and inner walls, in profile order."""
    rings = [(2, -2), (2, 2), (1, 2), (1, 1), (1, -1), (1, -2)]
    corners = [(-1, -1), (1, -1), (1, 1), (-1, 1)]
    vertices = [(x * r, y * r, z) for r, z in rings for x, y in corners]
    faces = []
    for i in range(len(rings)):
        if blocked and i == 3:
            # Two caps instead of the connecting inner wall, same triangle count.
            for first, z, direction in ((12, 1, 1), (16, -1, -1)):
                center = len(vertices)
                vertices.append((0, 0, z))
                for j in range(4):
                    faces.append((first + j, first + (j + direction) % 4, center))
            continue
        for j in range(4):
            a, b = 4 * i + j, 4 * i + (j + 1) % 4
            c, d = (a + 4) % 24, (b + 4) % 24
            faces.extend([(a, b, d), (a, d, c)])
    return MeshData(np.array(vertices), np.array(faces))


class TopologyVerificationTests(unittest.TestCase):
    def test_closed_but_blocked_bore_fails_both_constraints(self):
        options = {
            "expected_components": 1,
            "require_closed": True,
            "expected_euler_characteristic": 0,
            "expected_genus": 1,
        }
        good = verify_mesh(collar(), options=options)
        blocked = verify_mesh(collar(blocked=True), options=options)
        self.assertEqual(good["status"], "pass")
        self.assertEqual(blocked["status"], "fail")
        for key in ("topology", "closed", "components", "self_intersections"):
            self.assertEqual(blocked["checks"][key]["status"], "pass")
        for key, actual in (("euler_characteristic", 2), ("genus", 0)):
            check = blocked["checks"][key]
            self.assertEqual(check["status"], "fail")
            self.assertEqual(check["actual"], actual)
            self.assertEqual(check["expected"], options["expected_" + key])

    def test_total_genus_uses_all_shells_and_ignores_unreferenced_vertices(self):
        mesh = collar()
        pair = MeshData(
            np.vstack([mesh.vertices, mesh.vertices + [10, 0, 0], [20, 20, 20]]),
            np.vstack([mesh.faces, mesh.faces + len(mesh.vertices)]),
        )
        report = verify_mesh(pair)
        topology = report["metrics"]["topology"]
        self.assertEqual(topology["num_components"], 2)
        self.assertEqual(topology["euler_characteristic"], 0)
        self.assertEqual(topology["genus"], 2)
        self.assertNotIn("genus", report["checks"])

    def test_open_disk_has_euler_characteristic_but_no_closed_genus(self):
        mesh = MeshData(np.eye(3), np.array([[0, 1, 2]]))
        report = verify_mesh(
            mesh, options={"expected_euler_characteristic": 1, "expected_genus": 0}
        )
        self.assertEqual(report["status"], "unknown")
        self.assertEqual(report["checks"]["euler_characteristic"]["status"], "pass")
        self.assertEqual(report["checks"]["genus"]["status"], "unknown")
        self.assertIsNone(report["checks"]["genus"]["actual"])

    def test_invalid_mesh_cannot_claim_valid_surface_invariants(self):
        vertices = np.vstack([np.eye(3), [0, 0, 0], [-1, -1, 0]])
        for bad in ([0, 1, 2], [0, 0, 1], [0, 3, 4]):
            with self.subTest(bad=bad):
                mesh = MeshData(vertices, np.array([[0, 1, 2], bad]))
                report = verify_mesh(
                    mesh,
                    options={"expected_euler_characteristic": 1, "expected_genus": 0},
                )
                self.assertEqual(report["status"], "fail")
                for key in ("genus", "euler_characteristic"):
                    self.assertIsNone(report["checks"][key]["actual"])
                    self.assertEqual(report["checks"][key]["status"], "unknown")

    def test_closed_nonorientable_surface_has_no_orientable_genus(self):
        # The six-vertex triangulation of the projective plane is closed.
        # Its odd Euler characteristic must not be rounded down to genus 0.
        t = np.arange(6)
        faces = [
            [0, 1, 2],
            [0, 1, 3],
            [0, 2, 4],
            [0, 3, 5],
            [0, 4, 5],
            [1, 2, 5],
            [1, 3, 4],
            [1, 4, 5],
            [2, 3, 4],
            [2, 3, 5],
        ]
        mesh = MeshData(np.column_stack([t, t**2, t**3]), np.array(faces))
        report = verify_mesh(mesh, options={"expected_genus": 0})
        topology = report["metrics"]["topology"]
        self.assertTrue(topology["is_closed"])
        self.assertFalse(topology["is_orientable"])
        self.assertEqual(topology["euler_characteristic"], 1)
        self.assertEqual(report["checks"]["genus"]["status"], "unknown")
        self.assertEqual(report["status"], "fail")

    def test_signed_euler_and_nonnegative_genus_take_only_integers(self):
        mesh = collar()
        result = verify_mesh(mesh, options={"expected_euler_characteristic": -2})
        self.assertEqual(result["checks"]["euler_characteristic"]["status"], "fail")
        for key in ("expected_genus", "expected_euler_characteristic"):
            for invalid in (False, 1.5, "1"):
                with (
                    self.subTest(key=key, invalid=invalid),
                    self.assertRaises(ValueError),
                ):
                    verify_mesh(mesh, options={key: invalid})
        with self.assertRaises(ValueError):
            verify_mesh(mesh, options={"expected_genus": -1})
