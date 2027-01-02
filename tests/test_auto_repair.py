"""File-level repair decisions, preservation and independent delivery checks."""

import json
import unittest
import warnings
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

import numpy as np

from agentic_mesh import io as plain_io
from mesh_repair_advanced.auto_repair import auto_repair
from mesh_repair_advanced.backends.numpy_backend import NumpyBackend
from mesh_repair_advanced.cad import mesh_check
from mesh_repair_advanced.io import AssetIOError, load_mesh, save_mesh
from mesh_repair_advanced.stl import write_stl


def _force_binary_copy(mesh, staged):
    write_stl(staged, mesh.vertices, mesh.faces)


class AutoRepairTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.vertices = np.array(
            [[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]], dtype=float
        )
        self.faces = np.array([[0, 2, 1], [0, 1, 3], [0, 3, 2], [1, 2, 3]])
        self.source = self.root / "part.npz"
        np.savez(self.source, vertices=self.vertices, faces=self.faces)

    def review(self, source=None, **kwargs):
        source = source or self.source
        original = source.read_bytes()
        result = auto_repair(source, **kwargs)
        self.assertEqual(source.read_bytes(), original)
        report = Path(result["report_path"])
        manifest = Path(result["json_path"])
        self.assertEqual(manifest, report.with_name("report.json"))
        self.assertEqual(report.name, "report.html")
        self.assertTrue(report.read_text(encoding="utf-8"))
        self.assertEqual(json.loads(manifest.read_text(encoding="utf-8")), result)
        if result["output_path"] is None:
            self.assertFalse(result["export_verified"])
            self.assertEqual(set(report.parent.iterdir()), {manifest, report})
        else:
            self.assertTrue(result["export_verified"])
            output = Path(result["output_path"])
            self.assertEqual(output.parent, report.parent)
            self.assertEqual(output.suffix, source.suffix.lower())
            self.assertEqual(set(report.parent.iterdir()), {manifest, report, output})
            self.assertEqual(result["status"], "ready")
            self.assertEqual(result["after"]["input_path"], str(output))
        return result

    def test_stl_cleanup_proves_indexed_surface_and_rechecks_saved_file(self):
        source = self.root / "part.STL"
        write_stl(source, self.vertices, np.vstack([self.faces, self.faces[0]]))
        contract = {"expected_dimensions": [1, 1, 1], "expected_genus": 0}
        folder = self.root / "review"
        data = self.review(
            source, acceptance=contract, output_dir=folder, language="zh"
        )
        self.assertEqual(data["reason"], "repaired")
        self.assertEqual(data["scope"], "declared_geometry")
        self.assertEqual(data["operations"], ["clean", "orient"])
        self.assertEqual(data["before"]["topology"]["duplicate_faces"], 1)
        self.assertEqual(data["after"]["topology"]["duplicate_faces"], 0)
        self.assertTrue(data["guard"]["exact_indexed_surface"])
        self.assertEqual(data["stl_readback"], {
            "encoding": "binary", "exact_coordinates": True, "max_vertex_displacement": 0.0,
        })
        self.assertIn("二进制 STL · 回读后相对导出前的最大顶点位移 0",
                      Path(data["report_path"]).read_text(encoding="utf-8"))
        self.assertEqual(data["guard"]["status"], "accepted")
        self.assertEqual(
            data["guard"]["shape_method"], "sampled_symmetric_surface_distance"
        )
        self.assertEqual(Path(data["output_path"]), folder / "repaired.stl")
        checked = mesh_check(data["output_path"], acceptance=contract)
        for key in ("checks", "fingerprint", "status", "coverage"):
            self.assertEqual(checked[key], data["after"][key])

    def test_clean_and_inspect_only_make_fresh_reports(self):
        first = self.review()
        self.assertEqual(first["reason"], "already_ready")
        self.assertEqual(first["acceptance"], {})
        self.assertEqual(first["scope"], "geometry_only")
        first_path = self.root / "part-review" / "report.json"
        previous = first_path.read_bytes()
        np.savez(self.source, vertices=self.vertices, faces=self.faces[:3])
        second = self.review(mode="inspect", acceptance={"max_tests": 1})
        self.assertEqual(second["reason"], "inspection")
        self.assertEqual(second["scope"], "geometry_only")
        self.assertEqual(second["status"], "failed")
        self.assertEqual(Path(second["json_path"]).parent.name, "part-review-2")
        self.assertEqual(first_path.read_bytes(), previous)
        for result in (first, second):
            self.assertIsNone(result["after"])
            self.assertIsNone(result["output_path"])
            self.assertEqual(result["operations"], [])

    def test_npz_unused_outlier_removed_and_metadata_retained(self):
        np.savez(
            self.source,
            vertices=np.vstack([self.vertices, [99, 0, 0]]),
            faces=self.faces,
            metadata_json='{"units":"mm"}',
        )
        data = self.review()
        self.assertEqual(data["before"]["topology"]["unused_vertices"], 1)
        self.assertEqual(data["after"]["topology"]["unused_vertices"], 0)
        candidate = load_mesh(data["output_path"])
        self.assertEqual(candidate.metadata["units"], "mm")
        self.assertEqual(candidate.fingerprint(), data["after"]["fingerprint"])

    def test_obj_plain_triangle_input_preserves_indices_and_rejects_attributes(self):
        source = self.root / "shell.obj"
        source.write_text(
            "v 0 0 0\nv 1 0 0\nv 0 1 0\nv 0 0 1\nf 2 3 1\nf 4 2 1\nf 3 4 1\nf -1 -2 -3\n"
        )
        plain = source.read_text()
        data = self.review(source)
        self.assertEqual(data["before"]["topology"]["inward_components"], 1)
        self.assertEqual(data["after"]["topology"]["inward_components"], 0)
        output = plain_io.load_mesh(data["output_path"])
        np.testing.assert_array_equal(output.points, self.vertices)
        for extra in (
            "mtllib materials.mtl",
            "vt 0 1",
            "usemtl steel",
            "f 1/1 2/2 3/3",
            "f 1 2 3 4",
        ):
            with self.subTest(extra=extra):
                source.write_text(plain + extra + "\n")
                with self.assertRaisesRegex(ValueError, "plain"):
                    auto_repair(source)

    def test_open_solid_stays_open_and_surface_profile_allows_boundary(self):
        np.savez(self.source, vertices=self.vertices, faces=self.faces[:3])
        data = self.review()
        self.assertEqual(data["reason"], "checks_failed")
        self.assertEqual(data["after"]["topology"]["boundary_edges"], 3)
        self.assertIn("closed", data["after"]["failed_checks"])
        self.assertIsNone(data["output_path"])
        self.assertEqual(self.review(profile="surface")["status"], "ready")

    def test_failed_and_unresolved_checks_keep_candidate_private(self):
        np.savez(self.source, vertices=self.vertices, faces=self.faces[:, ::-1])
        for contract, status, name in [
            ({"expected_dimensions": [1, 2, 1]}, "failed", "dimensions"),
            ({"max_tests": 1}, "needs_review", "self_intersections"),
            ({"max_surface_distance": 1}, "needs_review", "reference_constraints"),
        ]:
            with self.subTest(contract=contract):
                data = self.review(acceptance=contract)
                self.assertEqual(data["status"], status)
                self.assertEqual(data["after"]["topology"]["inward_components"], 0)
                self.assertNotEqual(data["after"]["checks"][name]["status"], "pass")
                self.assertIsNone(data["output_path"])

    def ascii_source(self, vertices, faces):
        source = self.root / "precise.STL"
        lines = ["solid precise"]
        for face in faces:
            lines += ["facet normal 0 0 0", "outer loop"]
            lines.extend(
                "vertex " + " ".join(map(str, point)) for point in vertices[face]
            )
            lines += ["endloop", "endfacet"]
        source.write_text("\n".join([*lines, "endsolid precise"]))
        return source

    def test_ascii_cleanup_keeps_small_features_far_from_the_origin(self):
        for origin in [100_000.0, 1_000_000.0]:
            with self.subTest(origin=origin):
                vertices = origin + self.vertices * 0.1
                source = self.ascii_source(vertices, np.vstack([self.faces, self.faces[0]]))
                data = self.review(source)
                self.assertEqual(data["status"], "ready")
                self.assertEqual(data["stl_readback"], {
                    "encoding": "ascii", "exact_coordinates": True, "max_vertex_displacement": 0.0,
                })
                self.assertIn("ASCII STL · Maximum vertex displacement on readback 0",
                              Path(data["report_path"]).read_text(encoding="utf-8"))
                out = load_mesh(data["output_path"])
                np.testing.assert_array_equal(out.vertices[out.faces], vertices[self.faces])
                self.assertEqual(data["face_changes"]["removed_faces"], 1)
                self.assertEqual(data["face_changes"]["added_faces"], 0)
                self.assertEqual(data["face_changes"]["coverage"], "complete")
                self.assertEqual(data["face_changes"]["rows"][0]["reason"], "duplicate")

    def test_auto_withholds_rounded_stl_even_without_a_dimension_contract(self):
        source = self.ascii_source(1_000_000 + self.vertices * 0.1, self.faces[:, ::-1])
        with patch("mesh_repair_advanced.auto_repair.save_mesh", _force_binary_copy):
            data = self.review(source)
        self.assertEqual(data["status"], "needs_review")
        self.assertEqual(data["reason"], "export_mismatch")
        self.assertIsNone(data["output_path"])
        self.assertFalse(data["stl_readback"]["exact_coordinates"])
        self.assertAlmostEqual(data["stl_readback"]["max_vertex_displacement"], 0.025)

    def test_float32_rounding_must_still_meet_the_original_contract(self):
        self.vertices[1, 0] = length = 1.00000002
        source = self.ascii_source(self.vertices, self.faces[:, ::-1])
        contract = {"expected_dimensions": [length, 1, 1], "dimension_tolerance": 0}
        exact = self.review(source, acceptance=contract)
        self.assertTrue(exact["export_verified"])
        self.assertEqual(exact["after"]["checks"]["dimensions"]["status"], "pass")

        with patch("mesh_repair_advanced.auto_repair.save_mesh", _force_binary_copy):
            data = self.review(source, acceptance=contract)
        self.assertEqual(data["before"]["checks"]["dimensions"]["status"], "pass")
        self.assertEqual(data["after"]["checks"]["dimensions"]["status"], "fail")
        self.assertEqual(data["reason"], "export_mismatch")
        self.assertIsNone(data["output_path"])

    def test_guard_blocks_destroyed_geometry_and_coincident_seams(self):
        np.savez(self.source, vertices=self.vertices, faces=[[0, 0, 1]])
        rejected = self.review()
        self.assertEqual(rejected["reason"], "repair_blocked")
        self.assertEqual(rejected["guard"]["status"], "rejected")
        self.assertTrue(rejected["details"])
        self.assertIsNone(rejected["after"])
        self.faces[0, 0] = 4
        np.savez(
            self.source,
            vertices=np.vstack([self.vertices, self.vertices[0]]),
            faces=self.faces,
        )
        seam = self.review()
        self.assertEqual(seam["reason"], "repair_blocked")
        self.assertFalse(seam["guard"]["exact_indexed_surface"])
        self.assertIn("seam", seam["details"][0])
        self.assertIsNone(seam["output_path"])

    def test_file_error_or_corrupted_readback_never_publishes_a_result(self):
        np.savez(self.source, vertices=self.vertices, faces=self.faces[:, ::-1])

        def corrupt(mesh, target):
            changed = mesh.copy()
            changed.vertices *= 2
            save_mesh(changed, target)

        for fault in (OSError("No space left"), corrupt):
            with (
                self.subTest(fault=fault),
                patch("mesh_repair_advanced.auto_repair.save_mesh", side_effect=fault),
            ):
                data = self.review()
                self.assertEqual(data["reason"], "export_failed")
                self.assertEqual(data["status"], "failed")
                self.assertTrue(data["details"])
                self.assertIsNone(data["output_path"])

    def test_exact_guard_blocks_movement_within_generic_displacement_limit(self):
        np.savez(self.source, vertices=self.vertices, faces=self.faces[:, ::-1])
        apply = NumpyBackend.apply

        def moved(backend, mesh, op, parameters):
            result = apply(backend, mesh, op, parameters)
            if op == "orient":
                result.vertices[0, 0] += 1e-6
            return result

        with patch.object(NumpyBackend, "apply", moved):
            data = self.review()
        self.assertEqual(data["guard"]["status"], "accepted")
        self.assertFalse(data["guard"]["exact_indexed_surface"])
        self.assertEqual(data["reason"], "repair_blocked")
        self.assertIsNone(data["output_path"])

    def test_rejects_rich_or_invalid_npz_before_creating_reports(self):
        for extra in ({"uv": [[0, 1]]}, {"metadata_json": '{"blender_source":0}'}):
            np.savez(self.source, vertices=self.vertices, faces=self.faces, **extra)
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                auto_repair(self.source)
            self.assertEqual(set(self.root.iterdir()), {self.source})

    def test_repeated_npz_array_names_rejected_before_creating_reports(self):
        def append_array(archive_path, name, array):
            buffer = BytesIO()
            np.save(buffer, array, allow_pickle=False)
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", UserWarning)
                with ZipFile(archive_path, "a") as archive:
                    archive.writestr(name + ".npy", buffer.getvalue())

        for name, extra in [
            ("vertices", self.vertices * 10),
            ("faces", self.faces[:, ::-1]),
            ("metadata_json", np.asarray('{"units": "mm"}')),
        ]:
            with self.subTest(name=name):
                np.savez(
                    self.source,
                    vertices=self.vertices,
                    faces=self.faces,
                    metadata_json="{}",
                )
                append_array(self.source, name, extra)
                original = self.source.read_bytes()
                for geometry_only in (False, True):
                    with self.assertRaisesRegex(
                        AssetIOError, "Repeated array names in NPZ"
                    ):
                        load_mesh(self.source, geometry_only=geometry_only)
                with self.assertRaisesRegex(
                    AssetIOError, "Repeated array names in NPZ"
                ):
                    auto_repair(self.source)
                self.assertEqual(self.source.read_bytes(), original)
                self.assertEqual(set(self.root.iterdir()), {self.source})
        np.savez(self.source, vertices=self.vertices, faces=self.faces)
        np.testing.assert_array_equal(
            load_mesh(self.source).vertices, self.vertices
        )

    def test_validation_and_existing_output_fail_without_overwriting(self):
        saved = self.source.read_bytes()
        for kwargs in [
            {"profile": "aigc"},
            {"mode": "overwrite"},
            {"language": "unsupported"},
            {"output_dir": self.root},
            {"acceptance": {"require_closed": False}},
            {"acceptance": {"typo": 2}},
        ]:
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                auto_repair(self.source, **kwargs)
        self.assertEqual(set(self.root.iterdir()), {self.source})
        self.assertEqual(self.source.read_bytes(), saved)

    def test_no_symlink_redirection_or_late_target_overwrite(self):
        alias = self.root / "part-review"
        try:
            alias.symlink_to(self.root, target_is_directory=True)
        except OSError:
            self.skipTest("Symlinks unavailable")
        with self.assertRaisesRegex(ValueError, "symlink"):
            auto_repair(self.source, output_dir=alias / "destination")
        self.assertFalse((self.root / "destination").exists())
        data = self.review()
        self.assertEqual(Path(data["report_path"]).parent.name, "part-review-2")
        np.savez(self.source, vertices=self.vertices, faces=self.faces[:, ::-1])
        directory = self.root / "late"
        occupied = directory / "repaired.npz"

        def other_writer(mesh, staged):
            save_mesh(mesh, staged)
            occupied.write_bytes(b"other writer")

        with patch(
            "mesh_repair_advanced.auto_repair.save_mesh", side_effect=other_writer
        ):
            result = auto_repair(self.source, output_dir=directory)
        self.assertEqual(result["reason"], "export_failed")
        self.assertIsNone(result["output_path"])
        self.assertEqual(occupied.read_bytes(), b"other writer")
