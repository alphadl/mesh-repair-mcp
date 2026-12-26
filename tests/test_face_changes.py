"""Stable face IDs across cleanup, motion, withheld candidates and session reload."""

import csv
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np

from mesh_repair_advanced.agent_tools import dispatch_agent_tool
from mesh_repair_advanced.auto_repair import auto_repair
from mesh_repair_advanced.backends.numpy_backend import NumpyBackend
from mesh_repair_advanced.core import RepairSession
from mesh_repair_advanced.face_changes import compare_faces
from mesh_repair_advanced.io import save_mesh
from mesh_repair_advanced.localization import locate_defects
from mesh_repair_advanced.models import MeshData, RepairPolicy
from mesh_repair_advanced.workspace import WorkspaceManager


def tetra():
    return MeshData(
        [[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]],
        [[0, 2, 1], [0, 1, 3], [0, 3, 2], [1, 2, 3]],
    )


class FaceChanges(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.file = self.root / "sample.npz"

    def test_renumbering_winding_and_removals(self):
        mesh = tetra()
        mesh.faces = np.vstack([mesh.faces, [2, 1, 0], [2, 2, 2]])
        order = [2, 1, 3, 0]
        f = np.argsort(order)[mesh.faces[[2, 3, 1, 0]]]
        f[1] = f[1, ::-1]
        report = compare_faces(mesh, MeshData(mesh.vertices[order], f))
        self.assertEqual(report["moved_vertices"], 0)
        self.assertEqual(report["unchanged_faces"], 3)
        self.assertEqual(
            [
                (r["source_face_id"], r["candidate_face_id"], r["reason"])
                for r in report["rows"]
            ],
            [
                (3, 1, "winding_reversed"),
                (4, None, "duplicate"),
                (5, None, "degenerate"),
            ],
        )
        self.assertEqual(report["rows"][1]["retained_candidate_face_id"], 3)

    def test_hole_fill_with_small_shift_preserves_vertex_evidence(self):
        source = tetra()
        # A shallow gap makes the added surface fit the existing distance policy.
        source.vertices[3, 2] = 0.02
        source.faces = source.faces[:3]
        session = RepairSession(
            source, backend="numpy", policy=RepairPolicy(allow_fill_holes=True)
        )

        class FillFixture(NumpyBackend):
            supported_actions = ("fill_holes",)

            def apply(self, mesh, operation, parameters):
                mesh.faces = tetra().faces
                mesh.vertices[0] += [3e-5, 4e-5, 0]
                return mesh

        session.backend = FillFixture()
        event = session.apply("fill_holes")
        self.assertEqual(event["status"], "accepted", event.get("reasons"))
        report = session.result().to_dict()["face_changes"]
        self.assertEqual(report["moved_faces"], 3)
        self.assertEqual(report["moved_vertices"], 1)
        self.assertEqual(report["added_faces"], 1)
        self.assertAlmostEqual(report["max_displacement"], 5e-5)
        self.assertEqual(report["rows"][3]["candidate_face_id"], 3)
        self.assertEqual(
            report["rows"][1]["moved_vertices"][0]["after"], [3e-5, 4e-5, 0]
        )
        json.dumps(report, allow_nan=False)

    def test_unmapped_motion_is_not_zero(self):
        source = tetra()
        target = source.copy()
        target.vertices[3, 2] += 1e-10
        report = compare_faces(source, target)
        self.assertEqual(report["coverage"], "partial_motion")
        self.assertEqual(report["added_faces"], 3)
        self.assertEqual(report["removed_faces"], 3)
        self.assertIsNone(report["max_displacement"])
        source.vertices[3] = [0.5, 0, 0]
        self.assertIsNone(compare_faces(source, target)["moved_vertices"])

    def test_large_auto_and_mcp_pages_match(self):
        mesh = tetra()
        mesh.faces = np.vstack([mesh.faces, np.tile(mesh.faces[0], (26, 1))])
        save_mesh(mesh, self.file)
        original = self.file.read_bytes()
        result = auto_repair(self.file, language="zh")
        self.assertTrue(result["export_verified"], result.get("details"))
        edits = result["face_changes"]
        self.assertEqual(edits["target"], "verified_export")
        self.assertEqual(edits["candidate_fingerprint"], result["after"]["fingerprint"])
        self.assertEqual(edits["removed_faces"], 26)
        self.assertEqual(len(edits["rows"]), 24)
        path = Path(edits["csv_path"])
        self.assertEqual(sha256(path.read_bytes()).hexdigest(), edits["csv_sha256"])
        with path.open() as f:
            rows = list(csv.DictReader(f))
        self.assertEqual([int(r["source_face_id"]) for r in rows], list(range(4, 30)))
        html = Path(result["report_path"]).read_text(encoding="utf-8")
        self.assertIn("逐面变更", html)
        self.assertIn('href="face_changes.csv"', html)
        self.assertNotIn(str(self.root), html)
        manager = WorkspaceManager(self.root / "work")
        sid = manager.open(str(self.file), backend="numpy")["session_id"]
        manager.apply(sid, "clean", expected_version=0)
        response = dispatch_agent_tool(
            {
                "name": "mesh_session_inspect",
                "arguments": {"session_id": sid, "face_offset": 24, "locate": False},
            },
            workspace_root=manager.root,
        )
        self.assertTrue(response["ok"], response.get("error"))
        page = response["result"]["face_changes"]
        self.assertEqual([r["source_face_id"] for r in page["rows"]], [28, 29])
        self.assertIsNone(page["next_offset"])
        self.assertEqual(
            page["candidate_fingerprint"], response["result"]["fingerprint"]
        )
        self.assertEqual(self.file.read_bytes(), original)
        with self.assertRaises(ValueError):
            manager.inspect(sid, face_offset=-1)

    def test_numpy_witnesses_localized_and_visible_on_withheld_copy(self):
        source = MeshData(
            [
                [0, 0, 0],
                [2, 0, 0],
                [0, 2, 0],
                [0.2, 0.2, -1],
                [1.2, 0.2, 1],
                [0.5, 0.2, 1],
            ],
            [[0, 1, 2], [3, 4, 5]],
        )
        save_mesh(source, self.file)
        obs = locate_defects(source, backend="numpy")
        self.assertTrue(obs["self_intersections"]["detected"])
        self.assertEqual(obs["self_intersections"]["candidate_pairs"], [[0, 1]])
        regions = [
            r for r in obs["regions"] if r["kind"] == "self_intersection_candidates"
        ]
        self.assertEqual(regions[0]["face_indices"], [0, 1])
        result = auto_repair(self.file, profile="surface")
        self.assertIsNone(result["output_path"])
        self.assertEqual(result["before"]["intersections"]["status"], "fail")
        self.assertIn(
            "triangle_crossing", Path(result["report_path"]).read_text(encoding="utf-8")
        )
        if result["face_changes"]:
            self.assertEqual(result["face_changes"]["target"], "withheld_candidate")

    def test_unknown_for_degenerate_face(self):
        mesh = tetra()
        mesh.faces = np.vstack([mesh.faces, [0, 0, 1]])
        d = NumpyBackend().inspect(mesh)
        self.assertIsNone(d["self_intersection"])
        self.assertFalse(d["self_intersection_verified"])
        self.assertEqual(d["self_intersection_details"]["status"], "unknown")
