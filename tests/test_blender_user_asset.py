"""A user file, the delivery policy and an independent Blender importer."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np

from agentic_mesh.blender import find_blender
from examples import blender_user_asset as example
from agentic_mesh.io import load_mesh
from mesh_repair_advanced.stl import write_stl


ROOT = Path(__file__).resolve().parents[1]


class BlenderAssetTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.out = self.root / "New output"
        self.source = self.root / "user part.stl"
        # Cesium Box geometry, attribution in benchmarks/asset_regression/assets/NOTICE.md.
        box = ROOT / "benchmarks/asset_regression/assets/box.json"
        geometry = json.loads(box.read_text(encoding="utf-8"))
        self.v = np.array(geometry["vertices"])
        self.f = np.array(geometry["faces"])
        write_stl(self.source, self.v, np.vstack([self.f, self.f[0]]))
        self.original = self.source.read_bytes()

    def test_no_import_on_incomplete_or_failed_acceptance(self):
        with patch.object(example, "_readback") as readback:
            for contract, expected in [({"max_tests": 1}, "needs_review"),
                                       ({"expected_dimensions": [2, 1, 1]}, "failed")]:
                out = self.out / expected
                data = example.run(self.source, out, acceptance=contract)
                self.assertEqual(data["status"], expected)
                self.assertEqual(data["blender"]["status"], "skipped")
                self.assertFalse(data["export_verified"])
                self.assertFalse(list(out.glob("*.stl")))
            readback.assert_not_called()
        self.assertEqual(self.original, self.source.read_bytes())

    def test_disagreement_withholds_copy_and_reports_the_block(self):
        for reason in ["failed", "needs_review"]:
            with patch.object(example, "_readback", return_value={"status": reason}):
                out = self.out / reason
                data = example.run(self.source, out)
                self.assertEqual(data["status"], reason)
                self.assertEqual(data["auto_status"], "ready")
                self.assertFalse(data["export_verified"])
                self.assertIsNone(data["output_path"])
                self.assertNotIn("output_sha256", data)
                self.assertEqual(data["face_changes"]["target"], "withheld_candidate")
                self.assertFalse(list(out.glob("*.stl")))
                self.assertIn("Output withheld", (out / "report.html").read_text(encoding="utf-8"))
                with self.assertRaises(ValueError):
                    example.run(self.source, out)
        self.assertEqual(self.original, self.source.read_bytes())

    @unittest.skipUnless(find_blender(), "Requires Blender")
    def test_blender_imports_checked_stl_obj_and_npz(self):
        obj = ROOT / "examples/meshes/inverted-tetrahedron.obj"
        npz = self.root / "box.npz"
        np.savez(npz, vertices=self.v, faces=self.f[:, ::-1])
        for source in (self.source, obj, npz):
            with self.subTest(source=source):
                original = source.read_bytes()
                out = self.out / source.stem
                data = example.run(source, out, acceptance={"expected_components": 1})
                self.assertEqual(data["status"], "ready", data["details"])
                self.assertTrue(data["export_verified"])
                self.assertEqual(data["blender"]["status"], "ready")
                self.assertEqual(data["blender"]["checks"]["components"]["status"], "pass")
                self.assertTrue(data["blender"]["version"])
                self.assertTrue(Path(data["output_path"]).is_file())
                self.assertEqual(json.loads((out / "report.json").read_text(encoding="utf-8")), data)
                self.assertEqual(original, source.read_bytes())

    @unittest.skipUnless(find_blender(), "Requires Blender")
    def test_restore_binary_stl_collar_and_preserve_through_bore(self):
        gallery = ROOT / "examples/meshes/repair-gallery/missing-collar"
        damaged, intact = self.root / "damaged.stl", self.root / "intact.stl"
        for name, path in (("before", damaged), ("after", intact)):
            surface = load_mesh(gallery / f"{name}.obj")
            write_stl(path, np.array(surface.points), np.array(surface.triangles))
        original = (damaged.read_bytes(), intact.read_bytes())
        data = example.run(damaged, self.out, reference_path=intact,
                           restore_missing=True, acceptance={"expected_genus": 1})
        self.assertEqual(data["status"], "ready", data["details"])
        self.assertEqual(data["restoration"]["restored_faces"], 96)
        self.assertEqual(data["blender"]["topology"]["genus"], 1)
        self.assertEqual(data["blender"]["topology"]["boundary_edges"], 0)
        self.assertEqual(data["blender"]["coverage"]["surface_distance"],
                         "exact_oriented_triangles")
        self.assertEqual(original, (damaged.read_bytes(), intact.read_bytes()))

    @unittest.skipUnless(find_blender(), "Requires Blender")
    def test_float32_conversion_cannot_bypass_dimensions(self):
        source = self.root / "tight.npz"
        self.v[:, 0] *= 1.00000002
        np.savez(source, vertices=self.v, faces=self.f[:, ::-1])
        acceptance = {"expected_dimensions": [1.00000002, 1, 1], "dimension_tolerance": 0}
        reference = self.root / "reference.npz"
        np.savez(reference, vertices=self.v, faces=self.f)
        data = example.run(source, self.out, acceptance=acceptance, reference_path=reference)
        self.assertEqual(data["auto_status"], "ready")
        self.assertIn("dimensions", data["blender"]["failed_checks"])
        self.assertIn("surface_distance", data["blender"]["failed_checks"])
        self.assertEqual(data["status"], "failed")
        self.assertFalse(list(self.out.glob("*.npz")))

    @unittest.skipUnless(find_blender(), "Requires Blender")
    def test_float32_face_flip_is_blocked_even_on_an_open_sheet(self):
        source = self.root / "sheet.npz"
        points = [[0, 1000000., 0], [2, 1000000.093125, 0], [3, 1000000.094375, 0]]
        np.savez(source, vertices=points, faces=[[0, 1, 2]])
        data = example.run(source, self.out, profile="surface")
        self.assertEqual(data["auto_status"], "ready")
        self.assertEqual(data["status"], "failed")
        self.assertIn("flipped", data["blender"]["error"])
        self.assertFalse(data["export_verified"])
