"""Signed volume fixtures with intentional cavities, material islands and contacts."""

import unittest

import numpy as np

from mesh_repair_advanced import MeshData, RepairSession
from mesh_repair_advanced.backends.numpy_backend import NumpyBackend
from mesh_repair_advanced.operations import operation_specs


def shells(scales, shifts=None, inward=()):
    vertices = []
    faces = []
    base = np.array([[1, 1, 1], [-1, -1, 1], [-1, 1, -1], [1, -1, -1]], dtype=float)
    outer = np.array([[0, 2, 1], [0, 1, 3], [0, 3, 2], [1, 2, 3]])
    for i, scale in enumerate(scales):
        vertices.extend(scale * base + (shifts[i] if shifts is not None else 0))
        faces.extend(4 * i + (outer[:, ::-1] if i in inward else outer))
    return MeshData(vertices, faces)


def signs(mesh):
    return [
        int(np.sign(np.einsum("ij,ij->i", a, np.cross(b, c)).sum()))
        for shell in mesh.faces.reshape(-1, 4, 3)
        for a, b, c in [mesh.vertices[shell].transpose(1, 0, 2)]
    ]


class ShellOrientationTests(unittest.TestCase):
    def test_default_preserves_authored_cavity(self):
        mesh = shells([2, 0.5], inward={1})
        self.assertEqual(signs(mesh), [1, -1])
        session = RepairSession(mesh, backend="numpy")
        self.assertEqual(session.apply("orient")["status"], "accepted")
        self.assertEqual(session.mesh.fingerprint(), mesh.fingerprint())

    def test_solid_alternates_three_shells_and_independent_removes_cavity_winding(self):
        mesh = shells([2, 1, 0.5], inward={0, 2})
        backend = NumpyBackend()
        solid = backend.apply(mesh, "orient", {"shell_mode": "solid"})
        self.assertEqual(signs(solid), [1, -1, 1])
        independent = backend.apply(solid, "orient", {"shell_mode": "independent"})
        self.assertEqual(signs(independent), [1, 1, 1])
        self.assertEqual(signs(mesh), [-1, 1, -1])
        self.assertEqual(solid.metadata["orientation"]["cavity_shells"], 1)
        self.assertEqual(
            operation_specs(backend)["orient"]["parameters"]["properties"][
                "shell_mode"
            ]["default"],
            "preserve_nested",
        )

    def test_crossing_and_touching_require_a_decision(self):
        for shift in (0, 1, 2):
            mesh = shells([1, 1], shifts=[0, [shift, 0, 0]], inward={1})
            with self.assertRaisesRegex(ValueError, "ambiguous"):
                NumpyBackend().apply(mesh, "orient", {"shell_mode": "solid"})
            np.testing.assert_array_equal(
                NumpyBackend().apply(mesh, "orient", {}).faces, mesh.faces
            )

    def test_disjoint_shells_both_face_out_and_open_solid_is_refused(self):
        mesh = shells([1, 1], shifts=[0, [10, 0, 0]], inward={0, 1})
        self.assertEqual(signs(NumpyBackend().apply(mesh, "orient", {})), [1, 1])
        with self.assertRaisesRegex(ValueError, "closed shells"):
            NumpyBackend().apply(
                MeshData(mesh.vertices, mesh.faces[:1]),
                "orient",
                {"shell_mode": "solid"},
            )

    def test_inconsistent_overlapping_shells_fail_before_changing_input(self):
        mesh = shells([2, 0.5], inward={1})
        mesh.faces[0] = mesh.faces[0, ::-1]
        original = mesh.fingerprint()
        with self.assertRaisesRegex(ValueError, "explicit shell_mode"):
            NumpyBackend().apply(mesh, "orient", {})
        self.assertEqual(mesh.fingerprint(), original)
        self.assertEqual(
            signs(NumpyBackend().apply(mesh, "orient", {"shell_mode": "solid"})),
            [1, -1],
        )
