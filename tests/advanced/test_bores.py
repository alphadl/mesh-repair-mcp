"""Nominal bore measurements must distinguish shape, position and spacing."""

import json
from pathlib import Path
import runpy
import shutil
import subprocess
import tempfile
import unittest

import numpy as np

from agentic_mesh.plate_demo import plate_faces
from mesh_repair_advanced.backends.numpy_backend import NumpyBackend
from mesh_repair_advanced.bores import evaluate_bores, validate_bores
from mesh_repair_advanced.io import load_mesh
from mesh_repair_advanced.models import MeshData
from mesh_repair_advanced.verification import verify_mesh


plate = runpy.run_path(
    str(Path(__file__).resolve().parents[2] / "examples" / "cad_plate.py")
)["plate"]


def two_holes(**kwargs):
    points, ids = np.unique(plate(**kwargs).reshape(-1, 3), axis=0, return_inverse=True)
    return MeshData(points, ids.reshape(-1, 3))


def layered_plate(pitch):
    """Nine bore levels and split exterior edges on the top cap only."""
    bores = [(x, 0, 2.5) for x in (-pitch / 2, pitch / 2)]
    triangles = []
    for tri in plate_faces([60, 40, 6], bores, split=0):
        if np.ptp(tri[:, 2]) and np.all(np.abs(tri[:, 1]) < 5):
            for k in range(8):
                strip = tri.copy()
                strip[:, 2] = (tri[:, 2] + 6 * k) / 8
                triangles.append(strip)
            continue
        on_edge = (tri[:, 2] == 6) & (tri[:, 1] == 20)
        if np.count_nonzero(on_edge) == 2:
            a, b, c = np.roll(tri, -np.argmin(on_edge), axis=0)
            mid = (b + c) / 2
            triangles.extend([(a, b, mid), (a, mid, c)])
        else:
            triangles.append(tri)
    points, ids = np.unique(np.reshape(triangles, (-1, 3)), axis=0, return_inverse=True)
    return MeshData(points, ids.reshape(-1, 3))


def sleeve(samples=24, blocked=False, interior=()):
    """Round sleeve, optionally with two blind recesses instead of a bore."""
    rings = [(4, -2), (4, 2), (1, 2)]
    if blocked:
        rings.extend([(1, 1), (1, -1)])
    rings.extend(interior)
    rings.append((1, -2))
    angles = np.arange(samples) * 2 * np.pi / samples
    points = [(r * np.cos(t), r * np.sin(t), z) for r, z in rings for t in angles]
    faces = []
    for i in range(len(rings)):
        for j in range(samples):
            a = i * samples + j
            b = i * samples + (j + 1) % samples
            c, d = (b + samples) % len(points), (a + samples) % len(points)
            if blocked and i == 3:
                faces.extend([(a, b, len(points)), (d, c, len(points) + 1)])
            else:
                faces.extend([(a, b, d), (b, c, d)])
    if blocked:
        points.extend([(0, 0, 1), (0, 0, -1)])
    return MeshData(points, faces)


class BoreTests(unittest.TestCase):
    def setUp(self):
        self.one = [{"center": [0, 0], "diameter": 2}]
        self.pair = [{"center": [x, 0], "diameter": 5} for x in (-20, 20)]

    def test_both_rims_and_wall_required(self):
        mesh = sleeve()
        check = evaluate_bores(mesh, self.one)
        self.assertEqual(check["status"], "pass")
        self.assertEqual(check["measurements"][0]["rim_vertices"], 24)
        self.assertAlmostEqual(check["measurements"][0]["diameter"], 2)
        blind = sleeve(blocked=True)
        report = verify_mesh(blind, options={"expected_holes": self.one})
        self.assertTrue(report["metrics"]["topology"]["is_closed"])
        self.assertEqual(report["checks"]["holes"]["status"], "unknown")
        # Missing a wall triangle leaves both rim circles intact.
        self.assertEqual(
            evaluate_bores(MeshData(mesh.vertices, mesh.faces[1:]), self.one)["status"],
            "unknown",
        )

    def test_offset_and_diameter_have_independent_evidence(self):
        for options, center_error, diameter_error in [
            ({}, 0, 0),
            ({"dx": 0.5}, 0.5, 0),
            ({"radius": 2}, 0, 1),
        ]:
            with self.subTest(options=options):
                result = evaluate_bores(two_holes(**options), self.pair[::-1])
                self.assertEqual(result["status"], "fail" if options else "pass")
                right = result["measurements"][1]
                self.assertEqual(right["expected_index"], 0)
                self.assertAlmostEqual(right["center_error"], center_error)
                self.assertAlmostEqual(right["diameter_error"], diameter_error)
                json.dumps(result, allow_nan=False)

    def test_spacing_may_be_stricter_than_individual_center_tolerances(self):
        mesh = two_holes(dx=0.03)
        result = evaluate_bores(mesh, self.pair, {"distance": 40, "tolerance": 0.01})
        self.assertEqual(result["status"], "fail")
        self.assertTrue(all(m["status"] == "pass" for m in result["measurements"]))
        self.assertEqual(result["spacing_status"], "fail")
        self.assertAlmostEqual(result["spacing_error"], 0.03)
        self.assertAlmostEqual(result["measured_spacing"], 40.03)

    def test_exact_count_and_one_to_one_matching(self):
        missing = evaluate_bores(two_holes(missing=True), self.pair)
        self.assertEqual((missing["status"], missing["actual_count"]), ("fail", 1))
        mesh = two_holes()
        self.assertEqual(evaluate_bores(mesh, self.pair[:1])["status"], "fail")
        # The first target can take either rim but the second must take the left.
        broad = {"center": [-1, 0], "diameter": 5, "tolerance": 22}
        result = evaluate_bores(mesh, [broad, self.pair[0]])
        self.assertEqual(result["status"], "pass")
        self.assertEqual(result["measurements"][0]["expected_index"], 1)
        self.assertEqual(evaluate_bores(mesh, [self.pair[0]] * 2)["status"], "fail")

    def test_non_round_tapered_sparse_and_tilted_geometry_is_unknown(self):
        tapered = sleeve()
        tapered.vertices[48:72, :2] *= 1.1
        oval = sleeve()
        oval.vertices[:, 1] *= 1.2
        tilted = sleeve()
        tilted.vertices = tilted.vertices[:, [1, 2, 0]]
        for mesh in (tapered, oval, tilted, sleeve(8)):
            self.assertEqual(evaluate_bores(mesh, self.one)["status"], "unknown")

    def test_reindexing_unused_points_and_large_translation(self):
        mesh = sleeve(64)
        mesh.vertices += [100000, 200000, 300000]
        faces = np.roll(len(mesh.vertices) - 1 - mesh.faces[::-1], 1, axis=1)
        reordered = MeshData(np.vstack([mesh.vertices[::-1], [3, -4, 5]]), faces)
        expected = [{"center": [100000, 200000], "diameter": 2, "tolerance": 1e-6}]
        self.assertEqual(
            evaluate_bores(mesh, expected), evaluate_bores(reordered, expected)
        )
        self.assertEqual(evaluate_bores(reordered, expected)["status"], "pass")

    def test_pin_uses_polygon_edges_and_requested_axis(self):
        mesh = sleeve(24)
        pin = self.one[0] | {"pin_diameter": 1.8, "min_radial_clearance": 0.08}
        result = evaluate_bores(mesh, [pin])
        self.assertEqual(result["status"], "pass")
        gap = result["measurements"][0]["radial_clearance"]
        self.assertAlmostEqual(gap, np.cos(np.pi / 24) - 0.9)
        # The fitted circle allows 0.1, but this pin needs more space than the facets provide.
        tight = pin | {"min_radial_clearance": 0.095}
        for case in (tight, pin | {"center": [0.03, 0]}, pin | {"pin_diameter": 2}):
            with self.subTest(case=case):
                result = evaluate_bores(mesh, [case])
                self.assertEqual(result["status"], "fail")
                self.assertEqual(result["measurements"][0]["clearance_status"], "fail")
        outside = pin | {"center": [4, 0], "tolerance": 5}
        result = evaluate_bores(mesh, [outside])
        self.assertEqual(result["status"], "fail")
        self.assertFalse(result["measurements"][0]["pin_center_inside"])
        self.assertIsNone(result["measurements"][0]["radial_clearance"])

    def test_undersized_plate_rejects_pin_even_with_loose_diameter_tolerance(self):
        requested = [
            self.pair[0],
            self.pair[1]
            | {"pin_diameter": 4.4, "min_radial_clearance": 0.1, "tolerance": 1.1},
        ]
        for options, expected in [
            ({}, "pass"),
            ({"radius": 2}, "fail"),
            ({"dx": 0.5}, "fail"),
        ]:
            with self.subTest(options=options):
                result = evaluate_bores(two_holes(**options), requested)
                self.assertEqual(result["status"], expected)
                self.assertEqual(
                    result["measurements"][1]["clearance_status"], expected
                )

    def test_z_noise_accepts_only_nearly_flat_planes(self):
        mesh = sleeve()
        mesh.vertices[0, 2] += 1e-8
        self.assertEqual(evaluate_bores(mesh, self.one)["status"], "pass")
        mesh.vertices[0, 2] += 1e-3
        self.assertEqual(evaluate_bores(mesh, self.one)["status"], "unknown")

    def test_default_export_spacing_and_mismatched_edge_subdivision(self):
        for pitch, expected in [(40.08, "fail"), (40.0, "pass")]:
            with self.subTest(pitch=pitch):
                mesh = layered_plate(pitch)
                self.assertEqual(len(np.unique(mesh.vertices[:, 2])), 9)
                before = mesh.fingerprint()
                result = evaluate_bores(mesh, self.pair, {"distance": 40})
                self.assertEqual(result["status"], expected, result)
                self.assertEqual(result["coverage"], "multi_level_z_extrusion")
                self.assertEqual(result["spacing_status"], expected)
                self.assertAlmostEqual(result["measured_spacing"], pitch)
                self.assertEqual(
                    [m["status"] for m in result["measurements"]], ["pass"] * 2
                )
                self.assertEqual(before, mesh.fingerprint())
                flipped = MeshData(mesh.vertices, np.roll(mesh.faces[::-1], 1, axis=1))
                self.assertEqual(
                    evaluate_bores(flipped, self.pair, {"distance": 40}), result
                )

    def test_layer_subdivision_preserves_pin_clearance_and_diameter(self):
        pin = self.one[0] | {"pin_diameter": 1.8, "min_radial_clearance": 0.095}
        plain = evaluate_bores(sleeve(), [pin])
        self.assertEqual(plain["coverage"], "two_plane_z_extrusion")
        mesh = sleeve(interior=[(1, 1.75), (1, -0.75)])
        # Neither interface needs to be a horizontal plane.
        mesh.vertices[72:96:2, 2] -= 0.125
        result = evaluate_bores(mesh, [pin])
        self.assertEqual(result["status"], "fail")
        self.assertEqual(result["measurements"], plain["measurements"])

    def test_matching_rims_do_not_excuse_hidden_wall_changes(self):
        # All these meshes have exactly the same two circular openings.
        shifted = sleeve(interior=[(1, 0)])
        shifted.vertices[72:96, 0] += 0.02
        dent = sleeve(interior=[(1, 0)])
        dent.vertices[72, 0] -= 0.001
        for kind, mesh in [
            ("angled", shifted),
            ("local dent", dent),
            ("stepped", sleeve(interior=[(1, 1), (0.8, 1), (0.8, -1), (1, -1)])),
            ("blind", sleeve(blocked=True)),
            ("tapered", sleeve(interior=[(1.25, 0)])),
            ("folded", sleeve(interior=[(1, -1), (1, 1)])),
        ]:
            with self.subTest(kind=kind):
                result = evaluate_bores(mesh, self.one)
                self.assertEqual(result["status"], "unknown", result)
                self.assertNotIn("measurements", result)
                if kind == "folded":
                    self.assertIn("folds back", result["details"])

    def test_collinear_points_cannot_pad_a_sparse_rim(self):
        for n in [8, 16]:
            with self.subTest(corners=n):
                mesh = sleeve(2 * n, interior=[(1, 0)])
                xy = mesh.vertices.reshape(-1, 2 * n, 3)[:, :, :2]
                # Binary grid coordinates give exact midpoints on each chord.
                corners = np.rint(xy[:, ::2] * 2**22) / 2**22
                xy[:, ::2] = corners
                xy[:, 1::2] = (corners + np.roll(corners, -1, axis=1)) / 2
                result = evaluate_bores(mesh, self.one)
                if n == 8:
                    self.assertEqual(result["status"], "unknown")
                    self.assertIn("12 rim samples", result["details"])
                else:
                    self.assertEqual(result["status"], "pass")
                    self.assertEqual(result["measurements"][0]["rim_vertices"], n)

    def test_odd_seam_count_stays_unknown_even_with_stale_topology(self):
        mesh = sleeve(interior=[(1, 0)])
        previous = NumpyBackend().inspect(mesh)
        # Removing this outer face leaves a single unpaired diagonal.
        damaged = MeshData(mesh.vertices, mesh.faces[1:])
        result = evaluate_bores(damaged, self.one, topology=previous)
        self.assertEqual(result["status"], "unknown")
        self.assertIn("Unmatched side wall", result["details"])

    def test_resampled_cylinder_is_nominal_only(self):
        mesh = sleeve(48, interior=[(1, 0)])
        # Half a sample shift at mid-depth breaks the vertical generators.
        theta = (np.arange(48) + 0.5) * np.pi / 24
        mesh.vertices[144:192, :2] = np.column_stack((np.cos(theta), np.sin(theta)))
        result = evaluate_bores(mesh, self.one)
        self.assertEqual(result["status"], "pass")
        self.assertEqual(result["coverage"], "sampled_z_cylinders")
        self.assertLess(result["max_wall_radial_residual"], 1e-6)
        self.assertLess(result["max_wall_normal_angle_degrees"], 10)
        pin = self.one[0] | {"pin_diameter": 1, "min_radial_clearance": 0}
        self.assertEqual(evaluate_bores(mesh, [pin])["status"], "unknown")
        waist = sleeve(48, interior=[(1 - 0.5e-6, 0)])
        self.assertEqual(evaluate_bores(waist, self.one)["status"], "unknown")
        for defect in ("dent", "tilted", "fold", "coarse", "exterior"):
            with self.subTest(defect=defect):
                bad = mesh.copy()
                if defect == "dent":
                    bad.vertices[144, :2] *= 1 - 2e-6
                if defect == "tilted":
                    bad.vertices[144:192, 0] += 0.001
                if defect == "fold":
                    bad.vertices[144, 2] = 1.9999
                if defect == "coarse":
                    bad.vertices[144:192, :2] = np.roll(
                        bad.vertices[144:192, :2], 4, axis=0
                    )
                if defect == "exterior":
                    bad.vertices[0, 0] -= 0.01
                self.assertEqual(evaluate_bores(bad, self.one)["status"], "unknown")

    @unittest.skipUnless(shutil.which("solidcraft-cli"), "optional SolidCraft CLI")
    def test_native_solidcraft_cylinders(self):
        version = subprocess.check_output(["solidcraft-cli", "--version"], text=True)
        if "0.68.0" not in version.split():
            self.skipTest("SolidCraft 0.68.0 tessellation control")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "plate.json"
            for pitch, expected in [(40.08, "fail"), (40.0, "pass")]:
                commands = [
                    {
                        "command": "solid.box",
                        "params": {
                            "length": 60,
                            "width": 40,
                            "height": 6,
                            "center": [0, 0, 0],
                            "body_name": "Plate",
                        },
                    },
                    *[
                        {
                            "command": "solid.hole",
                            "params": {
                                "position": [x, 0, 3],
                                "diameter": 5,
                            },
                        }
                        for x in (-pitch / 2, pitch / 2)
                    ],
                ]
                path.write_text(json.dumps({"commands": commands}), encoding="utf-8")
                output = path.with_name(f"pitch-{pitch}.stl")
                subprocess.run(
                    [
                        "solidcraft-cli",
                        "run",
                        str(path),
                        "--out",
                        str(output),
                        "--quiet",
                    ],
                    check=True,
                    timeout=60,
                )
                mesh = load_mesh(output)
                result = evaluate_bores(mesh, self.pair, {"distance": 40})
                self.assertEqual(result["coverage"], "sampled_z_cylinders")
                self.assertEqual(result["status"], expected, result)
                self.assertEqual(result["spacing_status"], expected)
                self.assertAlmostEqual(result["measured_spacing"], pitch, places=4)
                self.assertTrue(
                    all(m["status"] == "pass" for m in result["measurements"])
                )

    def test_contract_validation(self):
        for target in [
            {},
            {"diameter": 0},
            {"pin_diameter": 1},
            {"min_radial_clearance": 0.05},
            {"pin_diameter": 0, "min_radial_clearance": 0.05},
            {"pin_diameter": 2, "min_radial_clearance": -0.05},
            {"diameter": -1},
            {"tolerance": -1},
            {"axis": "Y"},
            {"center": [1]},
            {"center": [False, 0]},
            {"diameter": float("nan")},
        ]:
            with self.assertRaises(ValueError):
                validate_bores([self.one[0] | target] if target else [])
        for value in ({}, {"distance": 0}, {"distance": 3, "tolerance": False}):
            with self.assertRaises(ValueError):
                validate_bores(self.pair, value)
        with self.assertRaises(ValueError):
            validate_bores(self.one, {"distance": 5})
        with self.assertRaises(ValueError):
            verify_mesh(sleeve(), options={"expected_hole_spacing": {"distance": 5}})
