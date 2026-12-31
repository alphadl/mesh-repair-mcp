"""Local untangling must preserve everything outside the bounded patch."""

from importlib.util import find_spec
import unittest
from unittest.mock import Mock, patch

import numpy as np

from mesh_repair_advanced import untangle_solver as solver


def fixture():
    # The second tetrahedron's apex crosses the sloping face of the first.
    # A disconnected third shell detects accidental global adjustments.
    tetra = np.array([(0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1)], dtype=float)
    triangles = np.array([(0, 2, 1), (0, 1, 3), (0, 3, 2), (1, 2, 3)])
    vertices = np.vstack((tetra, tetra + .333, tetra + 3)).astype(np.float32).astype(float)
    faces = np.vstack((triangles, triangles + 4, triangles + 8))
    return vertices, faces, [(3, 4), (3, 5), (3, 6)]


class SearchGuards(unittest.TestCase):
    def test_no_work_or_invalid_witnesses(self):
        v, f, pairs = fixture()
        for invalid in ([], pairs * 43, [(-1, 0)], [(0, len(f))], [(1, 2, 3)]):
            with self.subTest(count=len(invalid)):
                self.assertIsNone(solver.solve(v, f, invalid))
        v[-1, 0] = np.nan
        self.assertIsNone(solver.solve(v, f, pairs))

    def test_large_connected_patch_is_declined(self):
        v = np.arange(54).reshape(-1, 3)
        f = np.arange(18).reshape(-1, 3)
        pairs = [(0, i) for i in range(1, 6)]
        self.assertIsNone(solver.solve(v, f, pairs))

    def test_float32_collapse_stays_out_of_native_detector(self):
        detector = Mock()
        v, f, _ = fixture()
        local = solver._Patch(v[:4], f[:4], np.ones(4, bool), np.arange(4), 1., detector, np.arange(4))
        change = np.zeros(13)
        # This tiny residual is representable only before quantization.
        change[:3] = [1., 1e-55, 0.]
        with self.assertRaises(ValueError):
            local._probe(change)
        detector.assert_not_called()


@unittest.skipUnless(all(find_spec(name) for name in ("scipy", "igl", "threadpoolctl")),
                     "requires the untangle extra")
class LocalSolver(unittest.TestCase):
    def test_only_crossing_stars_move_and_repeat_is_stable(self):
        from igl.copyleft.cgal import remesh_self_intersections

        v, f, pairs = fixture()
        source = v.copy()
        result = solver.solve(v, f, pairs)
        self.assertIsNotNone(result)
        self.assertFalse(np.array_equal(result, source))
        np.testing.assert_array_equal(v, source)
        np.testing.assert_array_equal(result[8:], source[8:])
        np.testing.assert_array_equal(result.astype(np.float32), result)
        np.testing.assert_array_equal(result, solver.solve(v, f, pairs[::-1]))
        self.assertEqual(len(remesh_self_intersections(result, f, detect_only=True)[2]), 0)
        self.assertLess(np.linalg.norm(result - source, axis=1).max(),
                        .001 * np.linalg.norm(np.ptp(source, axis=0)))

    def test_exhaustion_and_native_errors_never_return_partial_results(self):
        v, f, pairs = fixture()
        with patch.object(solver, "_MAX_FITS", 0):
            self.assertIsNone(solver.solve(v, f, pairs))
        with patch("igl.copyleft.cgal.remesh_self_intersections", side_effect=RuntimeError):
            self.assertIsNone(solver.solve(v, f, pairs))
        np.testing.assert_array_equal(v, fixture()[0])
