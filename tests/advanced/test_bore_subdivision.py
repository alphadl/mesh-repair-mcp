"""A subdivision on the exterior must not change the evidence for a bore."""

from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np

from agentic_mesh.plate_demo import CONTRACT, write_stl
from mesh_repair_advanced.bores import evaluate_bores
from mesh_repair_advanced.cad import mesh_check
from mesh_repair_advanced.io import load_mesh, save_mesh
from mesh_repair_advanced.models import MeshData


def plate_pair(*, phase=0.5, top_radius=2.5):
    """Two independently sampled bores with no intermediate wall layers."""
    faces = []

    def strip(a, b, exterior=False):
        for i in range(len(a)):
            j = (i + 1) % len(a)
            if exterior and a[i, 0] == a[j, 0] == 0:
                continue  # Shared edge between the plate halves.
            faces.extend([(a[i], a[j], b[j]), (a[i], b[j], b[i])])

    for cx, x in [(-20, -30), (20, 0)]:
        corners = np.array([[x, -20], [x + 30, -20], [x + 30, 20], [x, 20]])
        xy = np.concatenate([
            np.linspace(a, b, 32, endpoint=False)
            for a, b in zip(corners, np.roll(corners, -1, axis=0))
        ])
        angles = np.arctan2(xy[:, 1], xy[:, 0] - cx)
        bottom = np.column_stack((xy, np.zeros(len(xy))))
        top = bottom + [0, 0, 6]
        lower = np.column_stack((
            cx + 2.5 * np.cos(angles), 2.5 * np.sin(angles), bottom[:, 2]
        ))
        angles += np.radians(phase)
        upper = np.column_stack((
            cx + top_radius * np.cos(angles), top_radius * np.sin(angles), top[:, 2]
        ))
        strip(bottom, top, exterior=True)
        strip(top, upper)
        strip(lower, bottom)
        strip(upper, lower)

    # Bisect just the exterior vertical edge at (-30, -20).
    refined = []
    for tri in np.asarray(faces):
        on_edge = np.all(tri[:, :2] == [-30, -20], axis=1)
        if on_edge.sum() == 2:
            c, a, b = np.roll(tri, -np.argmin(on_edge), axis=0)
            mid = (a + b) / 2
            refined.extend([(a, mid, c), (mid, b, c)])
        else:
            refined.append(tri)
    return np.asarray(faces), np.asarray(refined)


def indexed(triangles):
    points, ids = np.unique(triangles.reshape(-1, 3), axis=0, return_inverse=True)
    return MeshData(points, ids.reshape(-1, 3))


class BoreSubdivisionTests(unittest.TestCase):
    def test_stl_nominal_verdict_is_independent_of_exterior_split(self):
        walls, reports = [], []
        with TemporaryDirectory() as directory:
            for expected_faces, triangles in zip((1920, 1922), plate_pair()):
                self.assertEqual(len(triangles), expected_faces)
                path = Path(directory) / f"plate-{len(triangles)}.stl"
                write_stl(path, triangles)
                mesh = load_mesh(path)
                faces = mesh.vertices[mesh.faces]
                radius = np.hypot(abs(faces[:, :, 0]) - 20, faces[:, :, 1])
                walls.append(faces[np.all(abs(radius - 2.5) < 1e-5, axis=1)])
                report = mesh_check(path, acceptance=CONTRACT)
                self.assertEqual(report["status"], "ready", report["checks"]["holes"])
                reports.append(report["checks"]["holes"])
        self.assertEqual(len(walls[0]), 512)
        np.testing.assert_array_equal(*walls)
        self.assertEqual(reports[0], reports[1])
        self.assertEqual(reports[0]["coverage"], "sampled_z_cylinders")
        for end in ("lower_spacing", "upper_spacing"):
            self.assertAlmostEqual(reports[0][end], 40, places=5)

    def test_clearance_still_requires_vertical_facets(self):
        targets = deepcopy(CONTRACT["expected_holes"])
        targets[0].update(pin_diameter=4, min_radial_clearance=0.1)
        for phase, expected in [(0, "pass"), (0.5, "unknown")]:
            for triangles in plate_pair(phase=phase):
                result = evaluate_bores(indexed(triangles), targets)
                self.assertEqual(result["status"], expected, result)

    def test_both_ends_must_meet_the_drawing(self):
        targets = [h | {"tolerance": 1e-6} for h in CONTRACT["expected_holes"]]
        # Within 1 ppm of the fitted cylinder, but outside the diameter tolerance.
        for triangles in plate_pair(top_radius=2.500001):
            result = evaluate_bores(indexed(triangles), targets)
            self.assertEqual(result["status"], "fail", result)
            for hole in result["measurements"]:
                self.assertAlmostEqual(hole["diameter"], 5)
                self.assertAlmostEqual(hole["upper_rim"]["diameter"], 5.000002)
                self.assertAlmostEqual(hole["diameter_error"], 2e-6)

    def test_cad_edits_report_the_end_that_failed(self):
        request = ("60 x 40 x 6 mm mounting plate, two 5 mm through holes, "
                   "centers (-20,0) and (20,0) mm, spacing 40 mm, tolerance ±0.000001 mm.")
        for triangles in plate_pair(top_radius=2.500001):
            with TemporaryDirectory() as directory:
                path = save_mesh(indexed(triangles), Path(directory) / "plate.npz")
                report = mesh_check(path, requirements=request)
            self.assertEqual(report["failed_checks"], ["holes"])
            self.assertEqual(len(report["cad_corrections"]), 2)
            for item in report["cad_corrections"]:
                self.assertEqual((item["parameter"], item["rim"]), ("diameter", "upper"))
                self.assertAlmostEqual(item["measured"], 5.000002)

    def test_ambiguous_or_distorted_walls_still_require_review(self):
        for case in (
            {"top_radius": 2.500004},  # Radial residual above 1 ppm.
            {"phase": 0.00005},  # Nonzero projected edge span below 2 ppm.
            {"phase": 20},  # Wall normal outside 10 degrees.
        ):
            for triangles in plate_pair(**case):
                with self.subTest(case=case, faces=len(triangles)):
                    result = evaluate_bores(indexed(triangles), CONTRACT["expected_holes"])
                    self.assertEqual(result["status"], "unknown", result)

    def test_sampled_bores_do_not_allow_a_nonvertical_exterior(self):
        for triangles in plate_pair():
            mesh = indexed(triangles)
            corner = np.all(mesh.vertices == [-30, -20, 6], axis=1)
            mesh.vertices[corner, 0] += 0.001
            result = evaluate_bores(mesh, CONTRACT["expected_holes"])
            self.assertEqual(result["status"], "unknown", result)
