"""Check the bytes that would be published, including binary STL precision loss."""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

from mesh_repair_advanced.io import AssetIOError, load_mesh, save_mesh
from mesh_repair_advanced.models import MeshData
from mesh_repair_advanced.tools import repair_mesh
from mesh_repair_advanced.workspace import WorkspaceManager


class STLExportTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.mesh = MeshData(
            [[0, 0, 0], [1.00000004, 0, 0], [0, 1, 0], [0, 0, 1]],
            [[0, 2, 1], [0, 1, 3], [0, 3, 2], [1, 2, 3]],
        )
        self.source = save_mesh(self.mesh, self.root / "part.npz")
        self.target = self.root / "part.STL"
        self.manager = WorkspaceManager(self.root / "work")

    def open(self, **contract):
        return self.manager.open(
            str(self.source), backend="numpy", profile="solid", acceptance=contract
        )["session_id"]

    def test_rounding_breaks_dimensions_before_overwrite(self):
        sid = self.open(
            expected_dimensions=[1.00000004, 1, 1], dimension_tolerance=1e-9
        )
        before = self.manager.finalize(sid)
        self.assertEqual(before["delivery"]["status"], "ready")
        self.target.write_bytes(b"existing destination")
        with self.assertRaisesRegex(AssetIOError, "dimensions"):
            self.manager.export(
                sid, self.target, overwrite=True, accept_needs_review=True
            )
        self.assertEqual(self.target.read_bytes(), b"existing destination")
        self.assertEqual(
            self.manager.finalize(sid)["evidence_id"], before["evidence_id"]
        )
        self.assertFalse(list(self.root.glob(".mesh-repair-*")))

    def test_accepted_review_does_not_waive_original_reference(self):
        sid = self.open(max_surface_distance=1e-9, tolerance=1e-10)
        # Identical in-memory triangles prove zero deviation. Rounding the
        # staged STL is still checked against that original reference.
        self.assertEqual(
            self.manager.finalize(sid)["delivery"]["status"], "ready"
        )
        with self.assertRaisesRegex(AssetIOError, "surface_distance"):
            self.manager.export(sid, self.target, accept_needs_review=True)
        self.assertFalse(self.target.exists())

    def test_readback_preserves_unknown_and_records_candidate(self):
        sid = self.open(max_surface_distance=0.01)
        receipt = self.manager.export(sid, self.target, accept_needs_review=True)
        self.assertTrue(receipt["candidate_only"])
        self.assertEqual(receipt["readback"]["status"], "needs_review")
        self.assertEqual(receipt["readback"]["checks"]["surface_distance"], "unknown")
        self.assertEqual(
            receipt["readback"]["fingerprint"], load_mesh(self.target).fingerprint()
        )

    def test_unindexed_stl_cannot_merge_distinct_vertices_or_flatten_faces(self):
        for vertices, reason in (
            ([[1, 0, 0], [1 + 1e-8, 0, 0], [1, 1, 0]], "vertex sharing"),
            ([[0, 1, 0], [1, 1 + 1e-8, 0], [2, 1, 0]], "collapsed"),
            ([[0, 0, 0], [1e40, 0, 0], [0, 1, 0]], "float32 range"),
        ):
            with self.subTest(reason=reason):
                with self.assertRaisesRegex(AssetIOError, reason):
                    save_mesh(MeshData(vertices, [[0, 1, 2]]), self.target)
                self.assertFalse(self.target.exists())

    def test_corrupt_staged_file_is_checked_before_publication(self):
        def wrong_winding(path, vertices, faces):
            from mesh_repair_advanced.stl import write_stl

            write_stl(path, vertices, faces[:, ::-1])

        with patch("mesh_repair_advanced.io.write_stl", wrong_winding):
            with self.assertRaisesRegex(AssetIOError, "winding"):
                save_mesh(self.mesh, self.target)
        self.assertFalse(self.target.exists())
        self.assertFalse(list(self.root.glob(".mesh-repair-*")))

    def test_one_shot_detects_new_intersections_even_with_unchanged_indices(self):
        # The four vertices remain distinct, but all land on z = 1 in float32.
        thin = MeshData(
            [[0, 0, 1], [1, 0, 1], [0, 1, 1], [1, 1, 1 + 4e-8]],
            self.mesh.faces,
        )
        source = save_mesh(thin, self.root / "thin.npz")
        with self.assertRaisesRegex(AssetIOError, "self_intersections"):
            repair_mesh(str(source), str(self.target), backend="numpy", operations=[])
        self.assertFalse(self.target.exists())

    def test_one_shot_stl_keeps_two_shells_and_reports_actual_geometry(self):
        pair = MeshData(
            np.vstack(
                [self.mesh.vertices, self.mesh.vertices + [3, 0, 0], [100, 100, 100]]
            ),
            np.vstack([self.mesh.faces, self.mesh.faces + 4]),
        )
        source = save_mesh(pair, self.root / "pair.stl")
        reply = repair_mesh(
            str(source), str(self.target), backend="numpy", profile="solid"
        )
        self.assertEqual(reply["status"], "needs_review")
        self.assertEqual(reply["readback"]["num_components"], 2)
        self.assertEqual(reply["readback"]["boundary_edges"], 0)
        self.assertEqual(
            reply["readback"]["fingerprint"], load_mesh(self.target).fingerprint()
        )
