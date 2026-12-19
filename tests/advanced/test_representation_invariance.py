"""Check geometric evidence across equivalent triangle representations."""

import unittest

import numpy as np

from mesh_repair_advanced.models import MeshData
from mesh_repair_advanced.sampling import ordered_pair, sample_surface
from mesh_repair_advanced.verification import _surface_deviation, verify_mesh


def sheet(n):
    vertices = [[i, j, 0.0] for i in range(n) for j in range(n)]
    faces = []
    for i in range(n - 1):
        for j in range(n - 1):
            p = n * i + j
            faces.extend([(p + n, p + n + 1, p + 1), (p, p + n, p + 1)])
    return MeshData(vertices, faces)


def permute(mesh, seed=42):
    """Renumber vertices, shuffle faces, and cycle corners without reversing winding."""
    rng = np.random.default_rng(seed)
    order = rng.permutation(len(mesh.vertices))
    faces = np.argsort(order)[rng.permutation(mesh.faces)]
    return MeshData(mesh.vertices[order], np.roll(faces, 1, axis=1))


class RepresentationInvarianceTests(unittest.TestCase):
    def test_folded_corner_survives_face_swap_and_reindexing(self):
        grid = sheet(9)
        # Put the corner at an index missed by evenly spaced vertex sampling.
        order = np.arange(81)
        order[[0, 4]] = order[[4, 0]]
        flat = MeshData(grid.vertices[order], order[grid.faces])
        folded = flat.copy()
        folded.vertices[4] = [0.5, 0.5, np.sqrt(0.5)]  # 90 degrees about the diagonal.
        swapped = folded.copy()
        swapped.faces[[0, 1]] = swapped.faces[[1, 0]]
        options = {"max_surface_distance": 0.1, "max_normal_angle_degrees": 30}
        for name, mesh in [
            ("original", folded),
            ("swapped", swapped),
            ("permuted", permute(folded)),
        ]:
            with self.subTest(order=name):
                report = verify_mesh(mesh, reference=flat, options=options)
                checks = report["checks"]
                self.assertEqual(checks["surface_distance"]["status"], "fail")
                self.assertEqual(checks["normal_deviation"]["status"], "fail")
                self.assertAlmostEqual(
                    checks["normal_deviation"]["sampled_max_degrees"], 90
                )
                for row in report["metrics"]["surface_distance"]["directions"]:
                    self.assertEqual(row["samples_tested"], 128)

    def test_reindexing_both_sheets_preserves_nonuniform_distance_samples(self):
        flat = sheet(5)
        curved = flat.copy()
        x, y, z = curved.vertices.T
        z[:] = (1 + x**2 + 2 * y**2) / 100
        first = _surface_deviation(curved, flat, 12, 1024)
        second = _surface_deviation(permute(curved), permute(flat, seed=7), 12, 1024)
        for metric in ("max_distance", "p95_distance"):
            self.assertGreater(first[metric], 0)
            self.assertAlmostEqual(first[metric], second[metric], delta=1e-10)

    def test_both_sides_of_an_unchanged_crease_get_probed(self):
        folded = sheet(9)
        folded.vertices[0] = [0.5, 0.5, np.sqrt(0.5)]
        # With no edits, the crease alone must prioritize both small triangles.
        for mesh in (folded, permute(folded)):
            ordered, _ = ordered_pair(mesh, folded)
            self.assertFalse(ordered.changed.any())
            probes = sample_surface(ordered, 10)
            self.assertEqual(len(probes), 10)
            for triangle in folded.vertices[folded.faces[:2]]:
                center = triangle.mean(axis=0)
                hits = [idx for point, _, idx in probes if np.allclose(point, center)]
                self.assertTrue(hits)
                # A returned ID refers to the input, even after reindexing.
                np.testing.assert_allclose(
                    mesh.vertices[mesh.faces[hits[0]]].mean(axis=0), center
                )

    def test_vertex_peak_survives_the_allocation_of_face_probes(self):
        for n in (8, 17):
            # The peak can exceed the limit even when every adjacent
            # triangle centroid is below it. Test both sparse and dense grids.
            flat = sheet(n)
            raised = flat.copy()
            raised.vertices[n + 2, 2] = 1
            for mesh in (raised, permute(raised)):
                result = _surface_deviation(mesh, flat, 128, 2_000_000)
                self.assertAlmostEqual(result["max_distance"], 1)

    def test_small_displaced_patch_detected_in_both_directions(self):
        # No crease: the edited triangle is parallel to its original location.
        vertices = [
            [3 * i + x, y, 0.0] for i in range(128) for x, y in [(0, 0), (1, 0), (0, 1)]
        ]
        base = MeshData(vertices, np.arange(384).reshape(-1, 3))
        moved = base.copy()
        moved.vertices[3:6, 2] = 0.2
        for candidate in (moved, permute(moved)):
            for source, target in [(candidate, base), (base, candidate)]:
                metrics = _surface_deviation(source, target, 16, 4096)
                self.assertAlmostEqual(metrics["max_distance"], 0.2)
                directions = metrics["directions"]
                self.assertEqual(
                    [row["samples_tested"] for row in directions], [16, 16]
                )
                self.assertLessEqual(
                    sum(row["triangle_distance_tests"] for row in directions), 4096
                )

    def test_planar_retriangulation_does_not_create_a_defect_or_certify_bounds(self):
        # Tilt the plane so its unit normal has non-exact float components.
        corners = [[0, 0, 0], [1, 0, 1], [1, 1, 1], [0, 1, 0]]
        base = MeshData(corners, [[0, 1, 2], [0, 2, 3]])
        flipped = MeshData(corners, [[0, 1, 3], [1, 2, 3]])
        refined = MeshData(
            corners + [[0.5, 0.5, 0.5]], [[i, (i + 1) % 4, 4] for i in range(4)]
        )
        for candidate in (flipped, permute(refined)):
            report = verify_mesh(
                candidate,
                reference=base,
                options={"max_surface_distance": 1e-8, "max_normal_angle_degrees": 0},
            )
            for name in ("surface_distance", "normal_deviation"):
                self.assertEqual(report["checks"][name]["status"], "unknown")
                self.assertTrue(report["checks"][name]["sampled_pass"])
