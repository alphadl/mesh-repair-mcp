"""Run the built-in planner and leave a session that Python and MCP can resume."""

from __future__ import annotations

from pathlib import Path
from tempfile import mkdtemp

from mesh_repair_advanced.io import load_mesh, save_mesh
from mesh_repair_advanced.models import MeshData
from mesh_repair_advanced.workspace import WorkspaceManager, _json_write


def _new_directory(destination: str | Path | None) -> Path:
    if destination is None:
        return Path(mkdtemp(prefix="mesh-run-", dir=Path.cwd()))
    # Reject pre-existing directories (including symlinks) before writing anything.
    target = Path(destination).expanduser()
    try:
        target.mkdir(parents=True, exist_ok=False)
    except FileExistsError as exc:
        raise ValueError(
            f"Output already exists: {target}. Choose a new path or omit --out-dir."
        ) from exc
    return target.resolve()


def _session_run(
    source: Path, directory: Path, *, geometry_only: bool, save_candidate: bool
) -> dict:
    manager = WorkspaceManager(directory / "workspace")
    opened = manager.open(str(source), backend="numpy", geometry_only=geometry_only)
    session_id = opened["session_id"]
    trace = manager.explore(session_id)
    result = trace["result"]
    version = trace["current_version"]
    status = result["status"]
    candidate = None
    if status == "ready" or (status == "needs_review" and save_candidate):
        exported = manager.export(
            session_id,
            directory / "candidate.npz",
            accept_needs_review=save_candidate,
            expected_version=version,
        )
        candidate = exported["output_path"]
        if load_mesh(candidate).fingerprint() != result["output_fingerprint"]:
            raise ValueError(
                "Exported coordinates or face indices differ from the selected version"
            )

    report = {
        "schema_version": "1.0",
        "session_id": session_id,
        "workspace": str(manager.root),
        "version": version,
        "input": str(source),
        "status": status,
        "review_reasons": result["review_reasons"],
        "backend": result["backend"],
        "stop_reason": trace["stop_reason"],
        "before": result["before"],
        "after": result["after"],
        "face_changes": result["face_changes"],
        "actions": [
            {
                "operation": event["operation"],
                "status": event["status"],
                "reasons": event.get("reasons", []),
            }
            for row in trace["history"]
            if row.get("decision", {}).get("action") == "apply"
            and (event := row.get("feedback"))
        ],
        "candidate": candidate,
        "output_fingerprint": result["output_fingerprint"],
        "trajectory": trace["trajectory_path"],
        "report": str(directory / "report.json"),
    }
    _json_write(report["report"], report)
    return report


def run_repair(
    source: str | Path,
    *,
    out_dir: str | Path | None = None,
    geometry_only: bool = False,
    save_candidate: bool = False,
) -> dict:
    """Inspect, plan, edit a copy and reinspect; save the report in a new directory.

    The NumPy planner uses the surface profile and leaves open boundaries intact.
    A review-only candidate stays in the versioned workspace unless explicitly
    requested. Exports use NPZ to preserve float64 positions and triangle indices.
    """
    if type(geometry_only) is not bool or type(save_candidate) is not bool:
        raise ValueError("geometry_only and save_candidate must be booleans")
    source = Path(source).expanduser().resolve()
    if not source.is_file():
        raise ValueError(f"Input asset does not exist: {source}")
    directory = _new_directory(out_dir)
    return _session_run(
        source, directory, geometry_only=geometry_only, save_candidate=save_candidate
    )


def run_demo(*, out_dir: str | Path | None = None) -> dict:
    """Create a synthetic inward-facing tetrahedron with two common export defects."""
    directory = _new_directory(out_dir)
    # The last vertex is unused. The last face duplicates the first one.
    mesh = MeshData(
        [[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1], [2, 2, 2]],
        [[0, 1, 2], [0, 3, 1], [0, 2, 3], [1, 3, 2], [0, 1, 2]],
    )
    source = save_mesh(mesh, directory / "input.npz")
    return _session_run(source, directory, geometry_only=False, save_candidate=True)
