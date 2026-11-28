"""Deterministic geometry benchmarks with task invariants and bounded workers.

These are synthetic regression cases, not a representative DiT model dataset.
A passed preservation/detection invariant is deliberately distinct from a repair
being geometrically ready or a whole asset being semantically acceptable.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import argparse
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import uuid
from typing import Callable

import numpy as np

# Also supports Blender --python /absolute/path/mesh_repair/benchmark.py -- ...
if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mesh_repair_advanced import (
    BackendUnavailable,
    MeshData,
    RepairPolicy,
    RepairSession,
)
from mesh_repair_advanced.backends import get_backend


def _reserve_output_directory(value):
    """Own a fresh run directory rather than overwrite an existing dataset.

    A previously nonexistent requested directory remains the output directory.
    An existing directory is only a parent: a unique run_* child is reserved
    atomically, so repeated/concurrent runs preserve every earlier file.
    """
    requested = Path(value).expanduser().resolve()
    requested.parent.mkdir(parents=True, exist_ok=True)
    try:
        requested.mkdir()
        return requested, requested
    except FileExistsError:
        if not requested.is_dir():
            raise ValueError(
                "benchmark output_dir must be a directory, not an existing file"
            )
    for _ in range(16):
        run = requested / ("run_" + uuid.uuid4().hex)
        try:
            run.mkdir()
            return requested, run
        except FileExistsError:
            continue
    raise RuntimeError("could not reserve a fresh benchmark run directory")


def _write_json_exclusive(path, value):
    """Atomically install a new JSON file; never replace any existing path."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False)
    fd, name = tempfile.mkstemp(prefix=".benchmark-json-", dir=path.parent)
    temporary = Path(name)
    try:
        with os.fdopen(fd, "w", encoding="utf8") as stream:
            stream.write(payload + "\n")
        os.link(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


@dataclass(frozen=True)
class BenchmarkCase:
    id: str
    description: str
    factory: Callable[[], MeshData]
    goal: str = "repair"
    profile: str = "surface"
    required_actions: tuple[str, ...] = ()
    policy: dict = field(default_factory=dict)
    operations: tuple[dict, ...] | None = None
    checks: tuple[str, ...] = ()
    requires_intersection_check: bool = False

    def manifest(self):
        return {
            "id": self.id,
            "description": self.description,
            "source_kind": "synthetic",
            "goal": self.goal,
            "profile": self.profile,
            "policy": dict(self.policy),
            "required_actions": list(self.required_actions),
            "operations": list(self.operations)
            if self.operations is not None
            else None,
            "checks": list(self.checks),
            "requires_intersection_check": self.requires_intersection_check,
        }


def _tetra():
    return MeshData(
        np.asarray([[0.0, 0, 0], [1.0, 0, 0], [0, 1.0, 0], [0, 0, 1.0]]),
        np.asarray([[0, 2, 1], [0, 1, 3], [0, 3, 2], [1, 2, 3]]),
    )


def _cube():
    vertices = np.asarray(
        [
            [-1.0, -1, -1],
            [1.0, -1, -1],
            [1.0, 1, -1],
            [-1.0, 1, -1],
            [-1.0, -1, 1],
            [1.0, -1, 1],
            [1.0, 1, 1],
            [-1.0, 1, 1],
        ]
    )
    faces = np.asarray(
        [
            [0, 2, 1],
            [0, 3, 2],
            [4, 5, 6],
            [4, 6, 7],
            [0, 1, 5],
            [0, 5, 4],
            [1, 2, 6],
            [1, 6, 5],
            [2, 3, 7],
            [2, 7, 6],
            [3, 0, 4],
            [3, 4, 7],
        ]
    )
    return MeshData(vertices, faces)


def _combine(a, b):
    return MeshData(
        np.concatenate([a.vertices, b.vertices]),
        np.concatenate([a.faces, b.faces + len(a.vertices)]),
    )


def _inward():
    mesh = _tetra()
    mesh.faces = mesh.faces[:, [0, 2, 1]]
    return mesh


def _inconsistent():
    mesh = _cube()
    mesh.faces[0] = mesh.faces[0, [0, 2, 1]]
    return mesh


def _duplicate_vertices():
    mesh = _tetra()
    vertices = np.vstack([mesh.vertices, mesh.vertices[0]])
    faces = mesh.faces.copy()
    faces[0, 0] = 4
    return MeshData(vertices, faces)


def _duplicate_faces():
    mesh = _tetra()
    return MeshData(mesh.vertices, np.vstack([mesh.faces, mesh.faces[0]]))


def _degenerate_unused():
    mesh = _tetra()
    return MeshData(
        np.vstack(
            [
                mesh.vertices,
                [[100.0, 0, 0], [101.0, 0, 0], [102.0, 0, 0], [900.0, 900.0, 900.0]],
            ]
        ),
        np.vstack([mesh.faces, [[4, 5, 6]]]),
    )


def _sheet():
    return MeshData(
        np.asarray([[0.0, 0, 0], [1.0, 0, 0], [1.0, 1.0, 0], [0, 1.0, 0]]),
        np.asarray([[0, 1, 2], [0, 2, 3]]),
    )


def _missing_cap():
    mesh = _tetra()
    mesh.faces = mesh.faces[:3]
    return mesh


def _disconnected():
    a, b = _tetra(), _tetra()
    b.vertices += np.asarray([3.0, 0, 0])
    return _combine(a, b)


def _pinched_vertex():
    a, b = _tetra(), _tetra()
    b.vertices += 2
    return MeshData(
        np.concatenate([a.vertices, b.vertices[1:]]),
        np.concatenate([a.faces, np.where(b.faces == 0, 0, b.faces + 3)]),
    )


def _edge_non_manifold():
    return MeshData(
        np.asarray([[0.0, 0, 0], [1.0, 0, 0], [0, 1.0, 0], [0, -1.0, 0], [0, 0, 1.0]]),
        np.asarray([[0, 1, 2], [1, 0, 3], [0, 1, 4]]),
    )


def _intersecting_surfaces():
    # Two deliberately nonadjacent triangles intersect in their interiors.
    return MeshData(
        np.asarray(
            [
                [-1.0, -1, 0],
                [1.0, -1, 0],
                [0, 1.0, 0],
                [0, -0.5, -1],
                [0, -0.5, 1],
                [0, 0.5, 0],
            ]
        ),
        np.asarray([[0, 1, 2], [3, 4, 5]]),
    )


def _nested_shells():
    outer, inner = _cube(), _cube()
    inner.vertices *= 0.25
    return _combine(outer, inner)


def _scale_mix():
    a, b = _tetra(), _tetra()
    a.vertices *= 1e6
    b.vertices = b.vertices * 1e-4 + 2
    return _combine(a, b)


def _ruffled_sphere():
    # Explicit rings avoid duplicate pole vertices and zero-area polar faces.
    n_lat, n_lon = 12, 24
    vertices = [[0.0, 0.0, 1.0]]
    for lat in range(1, n_lat):
        phi = math.pi * lat / n_lat
        vertices.extend(
            [
                [
                    math.sin(phi) * math.cos(2 * math.pi * j / n_lon),
                    math.sin(phi) * math.sin(2 * math.pi * j / n_lon),
                    math.cos(phi),
                ]
                for j in range(n_lon)
            ]
        )
    bottom = len(vertices)
    vertices.append([0.0, 0.0, -1.0])
    faces = []
    for j in range(n_lon):
        faces.append([0, 1 + j, 1 + (j + 1) % n_lon])
    for lat in range(n_lat - 2):
        start = 1 + lat * n_lon
        next_start = start + n_lon
        for j in range(n_lon):
            a, b = start + j, start + (j + 1) % n_lon
            c, d = next_start + j, next_start + (j + 1) % n_lon
            faces.extend([[a, c, b], [b, c, d]])
    last = 1 + (n_lat - 2) * n_lon
    for j in range(n_lon):
        faces.append([last + j, bottom, last + (j + 1) % n_lon])
    mesh = MeshData(np.asarray(vertices), np.asarray(faces))
    # Tangential perturbation folds a local patch rather than changing only its
    # radial height; radial noise alone need not create self-intersections.
    rng = np.random.default_rng(20261127)
    mask = (mesh.vertices[:, 0] > 0.45) & (mesh.vertices[:, 2] > 0.05)
    mesh.vertices[mask] += rng.normal(0, 0.19, (int(mask.sum()), 3))
    return mesh


def benchmark_cases():
    """Fresh declarative fixtures; caller changes cannot affect later runs."""
    return [
        BenchmarkCase(
            "healthy_tetra",
            "Preserve an already valid closed tetrahedron",
            _tetra,
            goal="preserve",
            checks=("unchanged", "closed", "manifold", "outward"),
        ),
        BenchmarkCase(
            "healthy_cube",
            "Preserve an already valid triangulated cube",
            _cube,
            goal="preserve",
            checks=("unchanged", "closed", "manifold", "outward"),
        ),
        BenchmarkCase(
            "inward_shell",
            "Reverse a closed shell facing inward",
            _inward,
            checks=("closed", "manifold", "outward", "winding"),
        ),
        BenchmarkCase(
            "inconsistent_winding",
            "Repair inconsistent adjacent face winding",
            _inconsistent,
            checks=("closed", "manifold", "outward", "winding"),
        ),
        BenchmarkCase(
            "duplicate_vertices",
            "Weld exact duplicate seam vertices",
            _duplicate_vertices,
            checks=("closed", "manifold", "no_duplicate_vertices", "four_faces"),
        ),
        BenchmarkCase(
            "duplicate_faces",
            "Remove a repeated triangle",
            _duplicate_faces,
            checks=("closed", "manifold", "no_duplicate_faces", "four_faces"),
        ),
        BenchmarkCase(
            "degenerate_unused",
            "Remove zero-area distant garbage and unused vertices",
            _degenerate_unused,
            checks=(
                "closed",
                "manifold",
                "no_degenerate_faces",
                "no_unused_vertices",
                "four_faces",
            ),
        ),
        BenchmarkCase(
            "open_sheet",
            "Keep a deliberately open two-triangle surface open",
            _sheet,
            goal="preserve",
            checks=("unchanged", "four_boundary_edges", "two_faces"),
        ),
        BenchmarkCase(
            "missing_cap",
            "Close the missing tetrahedron face for a solid task",
            _missing_cap,
            profile="solid",
            required_actions=("fill_holes",),
            checks=("closed", "manifold", "four_faces"),
        ),
        BenchmarkCase(
            "disconnected_parts",
            "Keep two valid independent exterior parts",
            _disconnected,
            goal="preserve",
            checks=("unchanged", "two_components", "closed", "manifold"),
        ),
        BenchmarkCase(
            "pinched_vertex",
            "Detect a bow-tie vertex and avoid false ready status",
            _pinched_vertex,
            goal="detect_and_escalate",
            checks=("detect_bad_vertex", "not_false_ready"),
        ),
        BenchmarkCase(
            "non_manifold_edge",
            "Detect three faces sharing one edge",
            _edge_non_manifold,
            goal="detect_and_escalate",
            checks=("detect_bad_edge", "not_false_ready"),
        ),
        BenchmarkCase(
            "crossing_triangles",
            "Detect deliberately intersecting nonadjacent surfaces",
            _intersecting_surfaces,
            goal="detect_and_escalate",
            requires_intersection_check=True,
            checks=("detect_intersection", "not_false_ready"),
        ),
        BenchmarkCase(
            "nested_shells",
            "Retain nested shells unless removal is explicitly requested",
            _nested_shells,
            goal="preserve",
            checks=("unchanged", "two_components", "closed", "manifold"),
        ),
        BenchmarkCase(
            "mixed_component_scale",
            "Keep a small valid part next to a million-unit part",
            _scale_mix,
            goal="preserve",
            checks=("unchanged", "two_components", "no_degenerate_faces"),
        ),
        BenchmarkCase(
            "local_ruffle",
            "Reduce local fold intersections on a closed sphere",
            _ruffled_sphere,
            policy={"max_displacement_ratio": 0.3},
            required_actions=("fix_self_intersections",),
            requires_intersection_check=True,
            checks=(
                "intersection_reduced",
                "closed",
                "manifold",
                "vertex_count_preserved",
            ),
        ),
        BenchmarkCase(
            "solidify_sheet",
            "Create a closed thin wall from an open sheet",
            _sheet,
            profile="solid",
            required_actions=("solidify",),
            policy={
                "allow_solidify": True,
                "max_displacement_ratio": 0.2,
                "max_faces_ratio": 8.0,
            },
            operations=(
                {
                    "operation": "solidify",
                    "parameters": {"thickness": 0.1, "offset": 0.0},
                },
            ),
            checks=("closed", "manifold"),
        ),
    ]


def _check(name, before, after, source, result):
    if name == "unchanged":
        return source.fingerprint() == result.mesh.fingerprint()
    if name == "closed":
        return after.get("is_closed") is True
    if name == "manifold":
        return after.get("is_manifold") is True
    if name == "outward":
        return after.get("inward_components") == 0
    if name == "winding":
        return after.get("winding_consistent") is True
    if name == "four_faces":
        return after.get("num_faces") == 4
    if name == "two_faces":
        return after.get("num_faces") == 2
    if name == "two_components":
        return after.get("num_components") == 2
    if name == "four_boundary_edges":
        return after.get("boundary_edges") == 4
    if name == "vertex_count_preserved":
        return len(source.vertices) == len(result.mesh.vertices)
    if name.startswith("no_"):
        return after.get(name[3:]) == 0
    if name == "detect_bad_vertex":
        return before.get("non_manifold_vertices", 0) > 0
    if name == "detect_bad_edge":
        return before.get("non_manifold_edges", 0) > 0
    if name == "detect_intersection":
        return before.get("self_intersection") is True
    if name == "intersection_reduced":
        count_before = before.get("self_intersection_candidates")
        count_after = after.get("self_intersection_candidates")
        if isinstance(count_before, int) and isinstance(count_after, int):
            return count_before > 0 and count_after < count_before
        return (
            before.get("self_intersection") is True
            and after.get("self_intersection") is False
        )
    if name == "not_false_ready":
        known_remaining = (
            after.get("self_intersection") is True
            or after.get("is_manifold") is not True
        )
        return not (result.status == "ready" and known_remaining)
    raise ValueError(f"Unknown benchmark invariant {name}")


def _run_case(case, backend_name, artifact_dir=None):
    started = time.perf_counter()
    record = {
        **case.manifest(),
        "backend": backend_name,
        "status": "failed",
        "invariants_passed": False,
        "checks": {},
        "certified_ready": False,
        "limitations": [],
    }
    try:
        backend = get_backend(backend_name)
        absent = set(case.required_actions) - set(backend.supported_actions)
        if absent:
            record.update(
                status="skipped",
                skip_reason="Backend lacks operations: " + ", ".join(sorted(absent)),
            )
            return record
        source = case.factory()
        source_hash = source.fingerprint()
        # Known missing operations are checked before constructing newer policies.
        policy = RepairPolicy.for_profile(case.profile, **case.policy)
        session = RepairSession(source, backend=backend, policy=policy)
        before = session.inspect()
        if case.requires_intersection_check and before.get("self_intersection") is None:
            record.update(
                status="skipped",
                skip_reason="Backend does not perform intersection checks",
                before=before,
            )
            return record
        if case.operations is None:
            result = session.repair()
        else:
            for operation in case.operations:
                event = session.apply(
                    operation["operation"], operation.get("parameters", {})
                )
                if event["status"] != "accepted":
                    break
            result = session.result()
        report = result.to_dict()
        after = result.after
        checks = {
            name: bool(_check(name, before, after, source, result))
            for name in case.checks
        }
        checks["source_unchanged"] = source.fingerprint() == source_hash
        checks["unknown_not_ready"] = not (
            result.status == "ready"
            and (
                after.get("self_intersection") is None
                or after.get("self_intersection_verified") is not True
            )
        )
        checks["rejected_actions_not_ready"] = not (
            result.status == "ready"
            and result.events
            and result.events[-1]["status"] != "accepted"
        )
        record.update(
            status=result.status,
            invariants_passed=all(checks.values()),
            checks=checks,
            certified_ready=result.status == "ready",
            before=before,
            after=after,
            review_reasons=result.review_reasons,
            events=report["events"],
            input_fingerprint=source_hash,
            output_fingerprint=result.mesh.fingerprint(),
            limitations=after.get("limitations", []),
        )
        if artifact_dir:
            # Even direct --case/--artifacts calls cannot overwrite an existing
            # fixture directory. Parent runs already own a freshly reserved dir.
            folder = Path(artifact_dir) / case.id
            folder.mkdir(parents=True, exist_ok=False)
            for label, mesh in [("input", source), ("output", result.mesh)]:
                with (folder / (label + ".npz")).open("xb") as stream:
                    np.savez_compressed(
                        stream,
                        vertices=mesh.vertices,
                        faces=mesh.faces,
                        metadata_json=json.dumps(mesh.metadata, allow_nan=False),
                    )
            record["artifact_directory"] = str(folder.resolve())
        return record
    except BackendUnavailable as exc:
        record.update(status="skipped", skip_reason=str(exc))
        return record
    except Exception as exc:
        record.update(
            status="failed",
            invariants_passed=False,
            certified_ready=False,
            error={"type": type(exc).__name__, "message": str(exc)},
        )
        return record
    finally:
        record["elapsed_ms"] = round((time.perf_counter() - started) * 1000, 3)


def _child_command(backend):
    try:
        import bpy
    except ImportError:
        bpy = None
    path = str(Path(__file__).resolve())
    if bpy is not None:
        # A bpy process cannot execute a regular Python -m worker. A fresh
        # background Blender is also required for safe per-case native crashes.
        return [
            bpy.app.binary_path,
            "--background",
            "--factory-startup",
            "--python-exit-code",
            "1",
            "--python",
            path,
            "--",
        ]
    return [sys.executable, "-m", "mesh_repair_advanced.benchmark"]


def _isolated_case(case, backend, timeout, artifact_dir):
    with tempfile.TemporaryDirectory(prefix="mesh-benchmark-") as temporary:
        target = Path(temporary) / "result.json"
        command = _child_command(backend) + [
            "--case",
            case.id,
            "--backend",
            backend,
            "--result",
            str(target),
        ]
        if artifact_dir:
            command += ["--artifacts", str(Path(artifact_dir).resolve())]
        try:
            child = subprocess.run(
                command, capture_output=True, text=True, timeout=timeout
            )
            if child.returncode or not target.is_file():
                return {
                    **case.manifest(),
                    "backend": backend,
                    "status": "failed",
                    "invariants_passed": False,
                    "checks": {},
                    "certified_ready": False,
                    "error": {
                        "type": "WorkerFailure",
                        "message": f"Case worker exited {child.returncode}; no success inferred",
                        "stderr_tail": child.stderr[-2000:],
                    },
                }
            return json.loads(target.read_text())
        except subprocess.TimeoutExpired:
            return {
                **case.manifest(),
                "backend": backend,
                "status": "failed",
                "invariants_passed": False,
                "checks": {},
                "certified_ready": False,
                "error": {
                    "type": "Timeout",
                    "message": f"Case exceeded {timeout:g} seconds and worker was terminated",
                },
            }


def run_benchmark(
    backend="numpy", output_dir=None, case_ids=None, timeout=30, isolate=True
):
    """Run synthetic task invariants, preserving limited-coverage repair statuses.

    ``isolate=True`` uses a fresh process per case and bounds each case's runtime.
    ``isolate=False`` is useful for unit tests and trusted kernels; native crashes
    or hangs cannot be contained in that mode.

    An existing ``output_dir`` is a parent for a fresh ``run_<uuid>`` directory;
    a new path is used directly. Read ``output_directory`` / ``report_path`` in
    the returned report to find this run. Existing artifacts are never replaced.
    """
    if not isinstance(backend, str) or backend not in (
        "auto",
        "numpy",
        "native",
        "blender",
    ):
        raise ValueError("backend must be auto, numpy, native or blender")
    if (
        isinstance(timeout, bool)
        or not isinstance(timeout, (int, float))
        or not math.isfinite(timeout)
        or timeout <= 0
    ):
        raise ValueError("timeout must be finite and positive")
    if type(isolate) is not bool:
        raise ValueError("isolate must be boolean")
    if case_ids is not None and (
        not isinstance(case_ids, (list, tuple))
        or any(not isinstance(i, str) for i in case_ids)
    ):
        raise ValueError("case_ids must be a list of known IDs")
    if case_ids is not None and not case_ids:
        raise ValueError("case_ids must select at least one fixture")
    known = benchmark_cases()
    available = {case.id for case in known}
    if case_ids is not None and set(case_ids) - available:
        raise ValueError(
            "Unknown case IDs: " + ", ".join(sorted(set(case_ids) - available))
        )
    cases = [case for case in known if case_ids is None or case.id in case_ids]
    requested_output = None
    if output_dir is not None:
        requested_output, output_dir = _reserve_output_directory(output_dir)
    started = time.perf_counter()
    try:
        resolved = get_backend(backend).name
    except BackendUnavailable as exc:
        resolved = backend
        records = [
            {
                **case.manifest(),
                "backend": backend,
                "status": "skipped",
                "invariants_passed": False,
                "checks": {},
                "certified_ready": False,
                "skip_reason": str(exc),
            }
            for case in cases
        ]
    else:
        records = [
            _isolated_case(case, resolved, timeout, output_dir)
            if isolate
            else _run_case(case, resolved, output_dir)
            for case in cases
        ]
    counts = {
        status: sum(record["status"] == status for record in records)
        for status in ("ready", "needs_review", "failed", "skipped")
    }
    counts["invariants_passed"] = sum(
        record["invariants_passed"]
        for record in records
        if record["status"] != "skipped"
    )
    counts["invariants_failed"] = sum(
        not record["invariants_passed"]
        for record in records
        if record["status"] != "skipped"
    )
    goals = {}
    for goal in ("repair", "preserve", "detect_and_escalate"):
        selected = [record for record in records if record["goal"] == goal]
        goals[goal] = {
            "cases": len(selected),
            "invariants_passed": sum(
                record["invariants_passed"]
                for record in selected
                if record["status"] != "skipped"
            ),
            "invariants_failed": sum(
                not record["invariants_passed"]
                for record in selected
                if record["status"] != "skipped"
            ),
            "skipped": sum(record["status"] == "skipped" for record in selected),
            "ready": sum(record["status"] == "ready" for record in selected),
        }
    report = {
        "schema_version": "1.0",
        "backend": resolved,
        "fixture_count": len(records),
        "counts": counts,
        "goals": goals,
        "cases": records,
        "isolated_workers": isolate,
        "case_timeout_seconds": timeout,
        "requested_output_directory": str(requested_output)
        if requested_output
        else None,
        "output_directory": str(output_dir) if output_dir is not None else None,
        "report_path": str(output_dir / "benchmark_report.json")
        if output_dir is not None
        else None,
        "elapsed_seconds": round(time.perf_counter() - started, 3),
        "limitations": [
            "Synthetic deterministic cases are not a representative sample of real DiT or LLM assets.",
            "Passed preservation/detection invariants do not mean an unrepaired mesh is geometrically ready.",
            "Unknown or limited-coverage intersection checks are never counted as certified ready.",
            "Task semantics, materials after topology changes, and printable assembly quality need separate evaluation.",
        ],
    }
    if output_dir:
        _write_json_exclusive(output_dir / "benchmark_report.json", report)
    return report


def main(argv=None):
    if argv is None:
        argv = (
            sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else sys.argv[1:]
        )
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--backend", default="numpy", choices=["auto", "numpy", "native", "blender"]
    )
    parser.add_argument("--output-dir")
    parser.add_argument("--timeout", type=float, default=30)
    parser.add_argument("--case", dest="case_id")
    parser.add_argument("--result")
    parser.add_argument("--artifacts")
    parser.add_argument("--in-process", action="store_true")
    args = parser.parse_args(argv)
    if args.case_id:
        case = next(
            (case for case in benchmark_cases() if case.id == args.case_id), None
        )
        if case is None:
            parser.error("Unknown case ID")
        record = _run_case(case, args.backend, args.artifacts)
        if args.result:
            _write_json_exclusive(args.result, record)
        else:
            print(json.dumps(record, allow_nan=False))
        return 0
    report = run_benchmark(
        args.backend, args.output_dir, timeout=args.timeout, isolate=not args.in_process
    )
    print(
        json.dumps(
            {
                "backend": report["backend"],
                "fixture_count": report["fixture_count"],
                "counts": report["counts"],
                "output_directory": report["output_directory"],
                "report_path": report["report_path"],
            },
            allow_nan=False,
        )
    )
    return 1 if report["counts"]["invariants_failed"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
