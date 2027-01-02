"""STL describes ordered triangle corners, with no explicit vertex indices."""

from functools import partial
from pathlib import Path
import struct
import tempfile
import unittest

import numpy as np

from agentic_mesh.io import load_mesh as preview
from mesh_repair_advanced.io import AssetIOError, load_mesh
from mesh_repair_advanced.verification import verify_mesh


POINTS = np.array([[0.0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]])
TETRA = POINTS[[[1, 2, 3], [0, 3, 2], [0, 2, 1], [0, 1, 3]]]


def ascii_stl(triangles, *, normal=(0, 0, 0)):
    lines = ["solid part"]
    for triangle in triangles:
        lines.extend(["facet normal {} {} {}".format(*normal), "outer loop"])
        lines.extend(f"vertex {x} {y} {z}" for x, y, z in triangle)
        lines.extend(["endloop", "endfacet"])
    return ("\n".join(lines) + "\nendsolid part\n").encode("ascii")


def binary_stl(triangles, header=b"solid binary", *, normal=(0, 0, 0)):
    return struct.pack("<80sI", header, len(triangles)) + b"".join(
        struct.pack("<12fH", *normal, *triangle.flat, 0) for triangle in triangles
    )


class StlImportTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "part.stl"

    def read_pair(self, triangles, encode):
        self.path.write_bytes(encode(triangles))
        surface = preview(self.path)
        mesh = load_mesh(self.path)
        np.testing.assert_array_equal(mesh.vertices, surface.points)
        np.testing.assert_array_equal(mesh.faces, surface.triangles)
        np.testing.assert_array_equal(mesh.vertices[mesh.faces], triangles)
        return mesh

    def test_shared_positions_recover_a_closed_solid_without_reordering_facets(self):
        for encode in (ascii_stl, binary_stl):
            with self.subTest(encoding=encode.__name__):
                mesh = self.read_pair(TETRA, encode)
                self.assertEqual(len(mesh.vertices), 4)
                checks = dict(
                    require_closed=True, expected_components=1, expected_genus=0
                )
                self.assertEqual(verify_mesh(mesh, options=checks)["status"], "pass")

    def test_stale_facet_normals_do_not_override_triangle_winding(self):
        reversed_winding = TETRA.copy()
        reversed_winding[0] = reversed_winding[0, ::-1]

        for encode in (ascii_stl, binary_stl):
            with self.subTest(encoding=encode.__name__):
                # The same stale normal is written for every facet, even when
                # only one triangle's actual winding changes.
                with_normals = partial(encode, normal=(0, 0, 1))
                mesh = self.read_pair(TETRA, with_normals)
                self.assertEqual(verify_mesh(mesh)["checks"]["topology"]["status"], "pass")
                mesh = self.read_pair(reversed_winding, with_normals)
                self.assertEqual(verify_mesh(mesh)["checks"]["topology"]["status"], "fail")

    def test_a_real_crack_is_not_welded(self):
        cracked = TETRA.copy()
        cracked[1, 0, 0] = -(2.0**-40)
        for encode in (ascii_stl, binary_stl):
            with self.subTest(encoding=encode.__name__):
                mesh = self.read_pair(cracked, encode)
                self.assertEqual(len(mesh.vertices), 5)
                report = verify_mesh(mesh, options={"require_closed": True})
                self.assertEqual(report["checks"]["closed"]["boundary_edges"], 4)

    def test_shells_touching_at_one_corner_cannot_pass_as_one_solid(self):
        touching = np.concatenate([TETRA, -TETRA[:, ::-1]])
        mesh = self.read_pair(touching, binary_stl)
        report = verify_mesh(
            mesh, options={"require_closed": True, "expected_components": 1}
        )
        self.assertEqual(report["metrics"]["topology"]["non_manifold_vertices"], 1)
        self.assertEqual(report["checks"]["topology"]["status"], "fail")

    def test_explicit_ascii_solids_are_not_silently_combined(self):
        # Even equally named solids that touch at a point have separate indices.
        other = -TETRA[:, ::-1]
        self.path.write_bytes(ascii_stl(TETRA) + ascii_stl(other))
        with self.assertRaisesRegex(ValueError, "Multiple STL solids"):
            preview(self.path)
        with self.assertRaisesRegex(AssetIOError, "geometry_only"):
            load_mesh(self.path)
        mesh = load_mesh(self.path, geometry_only=True)
        self.assertEqual(len(mesh.vertices), 8)
        self.assertTrue((mesh.faces[:4] < 4).all())
        self.assertTrue((mesh.faces[4:] >= 4).all())
        np.testing.assert_array_equal(
            mesh.vertices[mesh.faces], np.vstack([TETRA, other])
        )
        objects = mesh.metadata["source_objects"]
        self.assertEqual([o["vertex_start"] for o in objects], [0, 4])

    def test_mixed_case_ascii_preserves_precision_and_reversed_winding(self):
        triangles = TETRA.copy()
        triangles[0] = triangles[0, ::-1]
        triangles[:, :, 0] *= 1 + 2.0**-40

        def mixed_case(faces):
            return ascii_stl(faces).replace(b"vertex", b"VeRtEx")

        mesh = self.read_pair(triangles, mixed_case)
        self.assertEqual(verify_mesh(mesh)["checks"]["topology"]["status"], "fail")

    def test_binary_header_can_declare_color_even_with_zero_attribute_words(self):
        self.path.write_bytes(binary_stl(TETRA, header=b"COLOR=\x01\x02\x03\xff"))
        with self.assertRaises(AssetIOError):
            load_mesh(self.path)
        geometry = load_mesh(self.path, geometry_only=True)
        self.assertIn("header_attributes", geometry.metadata["source_attributes"])
        np.testing.assert_array_equal(geometry.vertices[geometry.faces], TETRA)
