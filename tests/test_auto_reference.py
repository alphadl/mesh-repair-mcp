"""A trusted model supplies evidence, never blanket permission to fill holes."""

from contextlib import redirect_stdout
from hashlib import sha256
from io import StringIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np

from agentic_mesh.interfaces import main, StdioSession
from agentic_mesh.workspace import Workspace
from mesh_repair_advanced.auto_repair import auto_repair
from mesh_repair_advanced.cad import mesh_check
from mesh_repair_advanced.io import save_mesh

ROOT = Path(__file__).resolve().parents[1]
EXACT = "exact_oriented_triangles"


class ReferenceTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.source = self.root / "damaged part.npz"
        self.ref = self.root / "核准原件.npz"
        self.v = np.array([[0., 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]])
        self.f = np.array([[0, 2, 1], [0, 1, 3], [0, 3, 2], [1, 2, 3]])
        np.savez(self.source, vertices=self.v, faces=self.f[:-1])
        np.savez(self.ref, vertices=self.v[::-1], faces=3 - self.f[::-1, [1, 2, 0]])

    def assert_blocked(self, data):
        self.assertNotEqual(data["status"], "ready")
        self.assertFalse(data["export_verified"])
        self.assertIsNone(data["output_path"])
        self.assertFalse(list(Path(data["json_path"]).parent.glob("repaired.*")))

    def test_opt_in_preserves_reordered_reference_and_each_input(self):
        start = [x.read_bytes() for x in (self.source, self.ref)]
        for mode in ("inspect", "repair"):
            data = auto_repair(self.source, reference_path=self.ref, mode=mode)
            self.assert_blocked(data)
            self.assertNotIn("restore_missing", data["operations"])
        result = auto_repair(self.source, reference_path=self.ref, restore_missing=True,
                             acceptance={"expected_genus": 0, "expected_components": 1})
        self.assertTrue(result["export_verified"])
        self.assertEqual(result["reference"]["candidate_coverage"], EXACT)
        self.assertEqual(result["reference"]["readback_coverage"], EXACT)
        self.assertEqual(result["restoration"]["reference_face_ids"], [0])
        self.assertEqual(result["face_changes"]["added_faces"], 1)
        self.assertEqual(result["after"]["topology"]["boundary_edges"], 0)
        self.assertEqual(result["reference"]["sha256"], sha256(start[1]).hexdigest())
        self.assertEqual(result["output_sha256"], sha256(Path(result["output_path"]).read_bytes()).hexdigest())
        self.assertEqual(start, [x.read_bytes() for x in (self.source, self.ref)])

    def test_reference_can_clear_deviation_but_no_other_gate(self):
        np.savez(self.source, vertices=self.v, faces=self.f[:, ::-1])
        limit = {"max_surface_distance": 0}
        missing = auto_repair(self.source, acceptance=limit)
        self.assertEqual(missing["status"], "needs_review")
        self.assert_blocked(missing)
        exact = auto_repair(self.source, acceptance=limit, reference_path=self.ref)
        self.assertTrue(exact["export_verified"])
        self.assertEqual(exact["acceptance"], limit)
        self.assertTrue(exact["after"]["checks"]["surface_distance"]["exact_pass"])
        for extra in ({"max_tests": 1}, {"min_thickness": 0.01},
                      {"expected_dimensions": [1, 1, 2]}, {"expected_genus": 1}):
            with self.subTest(extra=extra):
                self.assert_blocked(auto_repair(self.source, reference_path=self.ref,
                                                acceptance=limit | extra))

    def test_sampled_match_is_inconclusive_and_cannot_authorize_restoration(self):
        moved = self.v.copy()
        moved[1, 0] += 0.01
        np.savez(self.ref, vertices=moved, faces=self.f)
        for restore in (False, True):
            np.savez(self.source, vertices=self.v, faces=self.f[:-1] if restore else self.f)
            result = auto_repair(self.source, reference_path=self.ref, restore_missing=restore,
                                 acceptance={"max_surface_distance": 10})
            self.assert_blocked(result)
            if restore:
                self.assertIn("identical", result["details"][0])
            else:
                self.assertEqual(result["status"], "needs_review")
                self.assertTrue(result["after"]["checks"]["surface_distance"]["sampled_pass"])

    def test_bad_reference_and_exhausted_search_withhold_geometry(self):
        for faces, options in ((self.f[:-1], {}), (self.f[:, ::-1], {}),
                               (self.f, {"max_tests": 1}), (self.f, {"expected_genus": 1})):
            np.savez(self.ref, vertices=self.v, faces=faces)
            result = auto_repair(self.source, reference_path=self.ref,
                                 restore_missing=True, acceptance=options)
            self.assert_blocked(result)
            self.assertNotEqual(result["reference"]["inspection"]["status"], "ready")
            self.assertFalse(result["operations"])

    def test_reject_aliases_incompatible_modes_and_flags(self):
        alias = self.root / "copy.npz"
        os.link(self.source, alias)
        for args in ({"reference_path": self.source}, {"reference_path": alias},
                     {"reference_path": "https://example.com/approved.stl"},
                     {"reference_path": self.ref, "restore_missing": "false"},
                     {"restore_missing": True},
                     {"restore_missing": True, "profile": "surface", "reference_path": self.ref},
                     {"restore_missing": True, "mode": "inspect", "reference_path": self.ref}):
            with self.subTest(args=args), self.assertRaises(ValueError):
                auto_repair(self.source, **args)
        self.assertFalse(list(self.root.glob("*-review*")))

    def test_replaced_reference_during_export_blocks_publication(self):
        def replace(mesh, path):
            save_mesh(mesh, path)
            self.ref.write_bytes(b"replaced")

        with patch("mesh_repair_advanced.auto_repair.save_mesh", side_effect=replace):
            result = auto_repair(self.source, reference_path=self.ref, restore_missing=True)
        self.assert_blocked(result)
        self.assertIn("Reference changed", result["details"][0])

    def test_cli_collar_restores_only_missing_walls(self):
        case = ROOT / "examples/meshes/repair-gallery/missing-collar"
        with redirect_stdout(StringIO()) as log:
            code = main(["auto", str(case / "before.obj"), "--reference", str(case / "after.obj"),
                         "--out-dir", str(self.root / "report"), "--restore-missing", "--json", "--lang", "zh"])
        result = json.loads(log.getvalue())
        self.assertEqual(code, 0, result["details"])
        self.assertEqual(result["restoration"]["restored_faces"], 96)
        self.assertEqual(result["face_changes"]["removed_faces"], 0)
        self.assertTrue(Path(result["face_changes"]["csv_path"]).is_file())
        self.assertIn("有向三角面完全匹配", Path(result["report_path"]).read_text(encoding="utf-8"))
        checked = mesh_check(result["output_path"], reference_path=case / "after.obj",
                             acceptance={"expected_genus": 1, "expected_components": 1,
                                         "max_surface_distance": 0, "max_normal_angle_degrees": 0})
        self.assertEqual(checked["status"], "ready")

    def test_mcp_resolves_project_reference_without_changing_catalog(self):
        session = StdioSession(Workspace(self.root / "workspace"), auto=True, project_dir=self.root)
        def rpc(method, **params):
            return session.handle({"jsonrpc": "2.0", "id": 1, "method": method, "params": params})
        rpc("initialize", protocolVersion="2025-06-18", capabilities={},
            clientInfo={"name": "test", "version": "1"})
        session.handle({"method": "notifications/initialized", "jsonrpc": "2.0"})
        tools = rpc("tools/list")["result"]["tools"]
        self.assertEqual(len(tools), 2)
        args = {"input_path": self.source.name, "reference_path": self.ref.name,
                "restore_missing": True, "output_dir": "checked"}
        reply = rpc("tools/call", name="mesh_auto_repair", arguments=args)["result"]
        self.assertFalse(reply["isError"], reply)
        data = reply["structuredContent"]
        self.assertEqual(data["status"], "ready")
        self.assertEqual(data["reference"]["path"], str(self.ref))
        self.assertEqual(data["reference"]["readback_coverage"], EXACT)
