"""Independently sampled rims must describe a single nominal through bore."""

import unittest

import numpy as np

from mesh_repair_advanced.bores import _compare, evaluate_bores
from mesh_repair_advanced.models import MeshData
from mesh_repair_advanced.plans import corrections
from mesh_repair_advanced.verification import verify_mesh


def sampled_sleeve(top_count=132, top_radius=4):
    """Join unequal rings in angular order, with a staggered interior layer."""
    points, faces, rings = [], [], []
    for radius, z, count, phase in [
        (12, 0, 64, 0),
        (12, 4, 64, 0),
        (top_radius, 4, top_count, 0.25),
        (4, 2, 133, 0.5),
        (4, 0, 133, 0),
    ]:
        angles = (np.arange(count) + phase) * (2 * np.pi / count)
        rings.append(np.arange(count) + len(points))
        points.extend(
            (45 + radius * np.cos(a), 16 + radius * np.sin(a), z) for a in angles
        )
    for left, right in zip(rings, rings[1:] + rings[:1]):
        m, n = len(left), len(right)
        i = j = 0
        while i < m or j < n:
            a, b = left[i % m], right[j % n]
            if (i + 1) * n <= (j + 1) * m:
                i += 1
                faces.append((a, left[i % m], b))
            else:
                j += 1
                faces.append((a, right[j % n], b))
    return MeshData(points, faces)


class BoreSamplingTests(unittest.TestCase):
    target = {"center": [45, 16], "diameter": 8, "tolerance": 0.05}

    def test_independent_float32_rims_and_reindexing(self):
        for count in (132, 133):
            with self.subTest(top_count=count):
                raw = sampled_sleeve(count)
                mesh = MeshData(raw.vertices.astype(np.float32), raw.faces)
                before = mesh.fingerprint()
                options = {"expected_holes": [self.target], "require_closed": True}
                checks = verify_mesh(mesh, options=options)["checks"]
                for name in ("topology", "self_intersections", "closed"):
                    self.assertEqual(checks[name]["status"], "pass")
                result = checks["holes"]
                self.assertEqual(result["status"], "pass", result)
                self.assertEqual(result["coverage"], "sampled_z_cylinders")
                diameter = result["measurements"][0]["diameter"]
                self.assertAlmostEqual(diameter, 8, places=5)
                self.assertEqual(before, mesh.fingerprint())
                faces = len(mesh.vertices) - 1 - mesh.faces[::-1]
                reordered = MeshData(mesh.vertices[::-1], faces)
                self.assertEqual(evaluate_bores(reordered, [self.target]), result)

    def test_nominal_fit_does_not_certify_clearance_or_wrong_size(self):
        mesh = sampled_sleeve()
        pin = self.target | {"pin_diameter": 6, "min_radial_clearance": 0.5}
        self.assertEqual(evaluate_bores(mesh, [pin])["status"], "unknown")
        for key, wrong in [("diameter", 8.5), ("center", [45.1, 16])]:
            self.assertEqual(
                evaluate_bores(mesh, [self.target | {key: wrong}])["status"], "fail"
            )

    def test_each_rim_must_meet_tight_design_tolerance(self):
        # Within 1 ppm of the cylinder, yet the top diameter misses by 3e-6.
        # Averaging the two rims would hide the miss.
        mesh = sampled_sleeve(top_radius=4 + 1.5e-6)
        target = self.target | {"tolerance": 2e-6}
        result = evaluate_bores(mesh, [target])
        self.assertEqual(result["status"], "fail")
        self.assertAlmostEqual(result["measurements"][0]["diameter_error"], 3e-6)

    def test_upper_spacing_controls_even_when_each_center_passes(self):
        targets = [self.target | {"center": [x, 16]} for x in (15, 45)]
        fits = [
            {"center": [x, 16], "diameter": 8,
             "upper_rim": {"center": [x + delta, 16], "diameter": 8}}
            for x, delta in [(15, -1e-6), (45, 1e-6)]
        ]
        check = _compare(fits, [], targets[::-1], {"distance": 30, "tolerance": 1e-6})
        self.assertTrue(all(item["status"] == "pass" for item in fits))
        self.assertEqual(check["status"], "fail")
        self.assertEqual(check["lower_spacing"], 30)
        self.assertAlmostEqual(check["upper_spacing"], 30.000002)
        self.assertEqual(check["measured_spacing"], check["upper_spacing"])
        report = {"failed_checks": ["holes"], "unknown_checks": [],
                  "checks": {"holes": dict(check, measurements=fits)}}
        edits = corrections(report, {"expected_holes": targets[::-1]})
        self.assertEqual([e["rim"] for e in edits], ["upper", "upper"])
        self.assertEqual([e["measured"] for e in edits], [m["upper_rim"]["center"] for m in fits])

    def test_cad_corrections_choose_the_controlling_rim_per_parameter(self):
        target = {"center": [0, 0], "diameter": 5, "tolerance": 1e-6}
        fits = [{"center": [0, 0], "diameter": 5.000002,
                 "upper_rim": {"center": [0, 2e-6], "diameter": 5}}]
        check = _compare(fits, [], [target], None)
        report = {"failed_checks": ["holes"], "unknown_checks": [],
                  "checks": {"holes": dict(check, measurements=fits)}}
        edits = corrections(report, {"expected_holes": [target]})
        self.assertEqual([(e["rim"], e["measured"]) for e in edits],
                         [("upper", [0, 2e-6]), ("lower", 5.000002)])

    def test_matching_nominal_rims_do_not_excuse_bad_walls(self):
        for defect in ("outer", "dent", "tilt", "taper"):
            with self.subTest(defect=defect):
                mesh = sampled_sleeve(top_radius=4.004 if defect == "taper" else 4)
                v = mesh.vertices
                if defect == "outer":
                    v[0, 0] += 0.001
                elif defect == "dent":
                    v[np.flatnonzero(v[:, 2] == 2)[0], 0] -= 0.001
                elif defect == "tilt":
                    v[v[:, 2] == 2, 0] += 0.001
                result = evaluate_bores(mesh, [self.target])
                self.assertEqual(result["status"], "unknown", result)
