"""Task-oriented benchmark tests; no optional geometry kernel is emulated."""

from __future__ import annotations
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from mesh_repair_advanced.benchmark import (
    benchmark_cases,
    main,
    run_benchmark,
    _run_case,
)
from mesh_repair_advanced.io import load_mesh, save_mesh
from mesh_repair_advanced.workspace import WorkspaceManager


class BenchmarkTests(unittest.TestCase):
    def test_cases_are_distinct_deterministic_and_explicitly_synthetic(self):
        first, second = benchmark_cases(), benchmark_cases()
        self.assertGreaterEqual(len(first), 16)
        self.assertEqual(len({case.id for case in first}), len(first))
        for a, b in zip(first, second):
            with self.subTest(case=a.id):
                self.assertEqual(a.factory().fingerprint(), b.factory().fingerprint())
                self.assertEqual(a.manifest()["source_kind"], "synthetic")
                self.assertIn(a.goal, ("repair", "preserve", "detect_and_escalate"))

    def test_numpy_detects_crossing_separately_from_delivery(self):
        report = run_benchmark("numpy", isolate=False)
        self.assertEqual(report["counts"]["ready"], 0)
        self.assertGreater(report["counts"]["needs_review"], 0)
        self.assertGreater(report["counts"]["skipped"], 0)
        cases = {case["id"]: case for case in report["cases"]}
        for name in (
            "healthy_tetra",
            "healthy_cube",
            "inward_shell",
            "inconsistent_winding",
            "duplicate_vertices",
            "duplicate_faces",
            "degenerate_unused",
            "open_sheet",
            "disconnected_parts",
            "pinched_vertex",
            "non_manifold_edge",
            "nested_shells",
            "mixed_component_scale",
        ):
            with self.subTest(case=name):
                self.assertTrue(cases[name]["invariants_passed"], cases[name])
                self.assertFalse(cases[name]["certified_ready"])
        self.assertEqual(cases["crossing_triangles"]["status"], "needs_review")
        self.assertTrue(cases["crossing_triangles"]["invariants_passed"])
        self.assertFalse(cases["crossing_triangles"]["certified_ready"])
        self.assertEqual(cases["missing_cap"]["status"], "skipped")

    def test_isolated_numpy_case_and_optional_artifacts_roundtrip(self):
        with tempfile.TemporaryDirectory() as directory:
            report = run_benchmark("numpy", directory, ["healthy_tetra"], timeout=10)
            self.assertTrue(report["isolated_workers"])
            record = report["cases"][0]
            self.assertTrue(record["invariants_passed"], record)
            actual = Path(report["output_directory"])
            self.assertEqual(actual.parent, Path(directory).resolve())
            self.assertTrue(actual.name.startswith("run_"))
            self.assertEqual(
                report["requested_output_directory"], str(Path(directory).resolve())
            )
            stored = json.loads(Path(report["report_path"]).read_text())
            self.assertEqual(stored["counts"], report["counts"])
            source = load_mesh(actual / "healthy_tetra" / "input.npz")
            result = load_mesh(actual / "healthy_tetra" / "output.npz")
            self.assertEqual(source.fingerprint(), result.fingerprint())

    def test_workspace_benchmark_preserves_tracked_original_and_existing_artifacts(
        self,
    ):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            dataset = root / "dataset"
            case_dir = dataset / "healthy_tetra"
            case_dir.mkdir(parents=True)
            # Same path and fixture ID that used to be overwritten by benchmark.
            source = case_dir / "input.npz"
            inward = next(
                case for case in benchmark_cases() if case.id == "inward_shell"
            ).factory()
            save_mesh(inward, source)
            previous_output = case_dir / "output.npz"
            previous_output.write_bytes(b"previous output")
            previous_report = dataset / "benchmark_report.json"
            previous_report.write_text('{"original":true}')
            before = {
                path: path.read_bytes()
                for path in (source, previous_output, previous_report)
            }
            manager = WorkspaceManager(root / "workspace")
            opened = manager.open(str(source), backend="numpy")
            first = manager.benchmark("numpy", str(dataset), ["healthy_tetra"])
            second = manager.benchmark("numpy", str(dataset), ["healthy_tetra"])
            for path, original in before.items():
                self.assertEqual(path.read_bytes(), original, str(path))
            self.assertEqual(load_mesh(source).fingerprint(), inward.fingerprint())
            self.assertNotEqual(first["output_directory"], second["output_directory"])
            for report in (first, second):
                actual = Path(report["output_directory"])
                self.assertEqual(actual.parent, dataset.resolve())
                self.assertTrue(actual.name.startswith("run_"))
                self.assertTrue(report["cases"][0]["invariants_passed"])
                self.assertTrue((actual / "healthy_tetra" / "input.npz").is_file())
                self.assertEqual(Path(report["report_path"]).parent, actual)
            self.assertEqual(manager.get_result(opened["session_id"])["version"], 0)

    def test_new_output_directory_keeps_requested_path_and_second_run_is_separate(self):
        with tempfile.TemporaryDirectory() as directory:
            requested = Path(directory) / "new_run"
            first = run_benchmark("numpy", requested, ["healthy_tetra"], isolate=False)
            self.assertEqual(first["output_directory"], str(requested.resolve()))
            old_report = Path(first["report_path"]).read_bytes()
            second = run_benchmark("numpy", requested, ["healthy_tetra"], isolate=False)
            self.assertEqual(
                Path(second["output_directory"]).parent, requested.resolve()
            )
            self.assertEqual(Path(first["report_path"]).read_bytes(), old_report)

    def test_direct_case_artifacts_reject_existing_case_without_false_success(self):
        with tempfile.TemporaryDirectory() as directory:
            case = next(
                case for case in benchmark_cases() if case.id == "healthy_tetra"
            )
            folder = Path(directory) / case.id
            folder.mkdir()
            path = folder / "input.npz"
            path.write_bytes(b"original asset")
            record = _run_case(case, "numpy", directory)
            self.assertEqual(path.read_bytes(), b"original asset")
            self.assertEqual(record["status"], "failed")
            self.assertEqual(record["error"]["type"], "FileExistsError")
            self.assertFalse(record["invariants_passed"])
            self.assertFalse(record["certified_ready"])
            self.assertFalse((folder / "output.npz").exists())

    def test_worker_result_configuration_refuses_existing_original_and_symlink(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "original.npz"
            save_mesh(benchmark_cases()[0].factory(), source)
            manager = WorkspaceManager(Path(directory) / "workspace")
            manager.open(str(source), backend="numpy")
            original = source.read_bytes()
            alias = Path(directory) / "result.json"
            alias.symlink_to(source)
            for result in (source, alias):
                with self.subTest(result=result), self.assertRaises(FileExistsError):
                    main(
                        [
                            "--case",
                            "healthy_tetra",
                            "--backend",
                            "numpy",
                            "--result",
                            str(result),
                        ]
                    )
                self.assertEqual(source.read_bytes(), original)
            self.assertTrue(alias.is_symlink())

    def test_existing_file_cannot_be_an_output_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            original = Path(directory) / "original.npz"
            original.write_bytes(b"original asset")
            with self.assertRaisesRegex(ValueError, "existing file"):
                run_benchmark("numpy", original, ["healthy_tetra"], isolate=False)
            self.assertEqual(original.read_bytes(), b"original asset")

    def test_invalid_selection_and_resource_controls(self):
        for kwargs in (
            {"case_ids": ["not-a-case"]},
            {"case_ids": "healthy_cube"},
            {"case_ids": []},
            {"timeout": float("nan")},
            {"timeout": 0},
            {"isolate": "yes"},
            {"backend": "pretend"},
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                run_benchmark(**kwargs)

    def test_worker_timeout_and_crash_are_failed_not_skipped(self):
        with patch(
            "mesh_repair_advanced.benchmark.subprocess.run",
            side_effect=subprocess.TimeoutExpired("worker", 1),
        ):
            report = run_benchmark("numpy", case_ids=["healthy_tetra"], timeout=1)
            self.assertEqual(report["counts"]["failed"], 1)
            self.assertEqual(report["cases"][0]["error"]["type"], "Timeout")
            self.assertFalse(report["cases"][0]["invariants_passed"])
        with patch(
            "mesh_repair_advanced.benchmark.subprocess.run",
            return_value=subprocess.CompletedProcess([], -11, "", "native crashed"),
        ):
            report = run_benchmark("numpy", case_ids=["healthy_tetra"])
            self.assertEqual(report["cases"][0]["error"]["type"], "WorkerFailure")
            self.assertFalse(report["cases"][0]["certified_ready"])

    def test_missing_native_is_explicit_skip_when_not_installed(self):
        from mesh_repair_advanced import BackendUnavailable
        from mesh_repair_advanced.backends import get_backend

        try:
            get_backend("native")
        except BackendUnavailable:
            report = run_benchmark("native", case_ids=["healthy_tetra"], isolate=False)
            self.assertEqual(report["counts"]["skipped"], 1)
            self.assertIn("Native repair needs", report["cases"][0]["skip_reason"])
        else:
            self.skipTest("Native integration is available and is tested separately")


if __name__ == "__main__":
    unittest.main()
