"""One-file conservative mesh review with an independently checked export."""

from __future__ import annotations

from copy import deepcopy
from itertools import count
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import BadZipFile

import numpy as np

from agentic_mesh import io as plain_io
from agentic_mesh.geometry import Surface, _has_area

from .acceptance import evaluate, freeze_contract
from .backends.numpy_backend import _valid_faces
from .cad import _scope, _summary
from .core import RepairSession
from .io import load_mesh, save_mesh
from .models import MeshData, RepairPolicy
from .stl import check_stl


def _local_path(value):
    if not isinstance(value, (str, Path)) or not str(value) or "://" in str(value):
        raise ValueError("Provide a non-empty local file or directory path")
    path = Path(value).expanduser().absolute()
    # macOS routes standard temporary paths through these two system links.
    if sys.platform == "darwin" and path.parts[1:2] in (("tmp",), ("var",)):
        alias = Path(*path.parts[:2])
        if alias.resolve() == Path("/private") / alias.name:
            path = alias.resolve().joinpath(*path.parts[2:])
    for part in (*reversed(path.parents), path):
        if part.is_symlink() or (hasattr(part, "is_junction") and part.is_junction()):
            raise ValueError(f"Choose a path without symlinks: {part}")
    return path.resolve()


def _new_directory(source, output_dir):
    if output_dir is not None:
        directory = _local_path(output_dir)
        try:
            directory.mkdir(mode=0o700, parents=True)
        except FileExistsError as exc:
            raise ValueError("output_dir must be a new directory") from exc
        return directory
    for attempt in count(1):
        suffix = "" if attempt == 1 else f"-{attempt}"
        directory = source.with_name(f"{source.stem}-review{suffix}")
        try:
            directory.mkdir(mode=0o700)
            return directory
        except FileExistsError:
            continue


def _read(path):
    if path.suffix.lower() == ".obj":
        # The plain reader rejects UVs, normals, groups and materials rather
        # than silently losing them or loading external material files.
        surface = plain_io.load_mesh(path)
        return MeshData(surface.points, surface.triangles, {"source_path": str(path)})
    try:
        mesh = load_mesh(path)
    except BadZipFile as exc:
        raise ValueError("Corrupt NPZ archive. Re-export the geometry file.") from exc
    if not isinstance(mesh.metadata.get("blender_source", {}), dict):
        raise ValueError("NPZ blender_source metadata must be a JSON object")
    return mesh


def _inspect(source, session, contract):
    evidence = evaluate(None, 0, session, None, contract)
    result = _summary(source, evidence)
    for name in ("unused_vertices", "duplicate_vertices"):
        result["topology"][name] = evidence["verification"]["metrics"]["topology"][name]
    return result


def _surface(mesh):
    """Canonicalize indexed triangles modulo orientation, duplicates and order."""
    valid = _valid_faces(mesh)
    # Never certify deletion of a tiny real feature rounded to zero by cleanup.
    for face in mesh.faces[~valid]:
        if _has_area(mesh.vertices[face].tolist(), (0, 1, 2)):
            raise ValueError("Cleanup would discard a nonzero-area triangle")
    used, local = np.unique(mesh.faces[valid].ravel(), return_inverse=True)
    positions, inverse = np.unique(mesh.vertices[used], axis=0, return_inverse=True)
    if len(positions) != len(used):
        raise ValueError("Coincident indexed vertices may form an intentional seam")
    triangles = inverse.ravel()[local].reshape(-1, 3)
    return positions, np.unique(np.sort(triangles, axis=1), axis=0)


def _check_surface(original, candidate):
    points, faces = _surface(original)
    new_points, new_faces = _surface(candidate)
    if not np.array_equal(points, new_points) or not np.array_equal(faces, new_faces):
        raise ValueError("The repair changed the indexed triangle surface")


def _export(data, mesh, target, policy, contract):
    """Keep bytes private until both format round-trip and delivery checks pass."""
    try:
        with TemporaryDirectory(dir=_local_path(target.parent)) as folder:
            staged = Path(folder) / target.name
            if target.suffix == ".obj":
                plain_io.save_mesh(Surface(mesh.vertices, mesh.faces), staged)
            else:
                save_mesh(mesh, staged)
            decoded = _read(staged)
            if target.suffix == ".stl":
                check_stl(mesh.vertices, mesh.faces, decoded)
            elif decoded.fingerprint() != mesh.fingerprint():
                raise ValueError("Readback changed indexed geometry")
            readback = RepairSession(decoded, backend="numpy", policy=policy)
            checked = _inspect(data["input_path"], readback, contract)
            if checked["status"] != "ready":
                data.update(
                    status=checked["status"], reason="export_mismatch", after=checked
                )
                return decoded
            os.link(staged, target)  # Fails atomically on a concurrent name collision.
    except (OSError, ValueError) as exc:
        data.update(status="failed", reason="export_failed", details=[str(exc)])
        return mesh
    checked["input_path"] = str(target)
    data.update(
        status="ready",
        reason="repaired",
        output_path=str(target),
        export_verified=True,
        after=checked,
    )
    return decoded


def _repair(data, original, session, target, contract):
    operations = ["clean", "orient"]
    event = session.apply_batch([{"operation": name} for name in operations])
    guard = data["guard"] = {
        "status": event["status"],
        "reasons": event.get("reasons", []),
        "shape_method": event.get("shape_change", {}).get("method"),
        "exact_indexed_surface": None,
    }
    if not event["committed"]:
        data.update(status="failed", reason="repair_blocked", details=guard["reasons"])
        return None
    data["operations"] = operations
    candidate = session.mesh
    # The session's generic displacement guard uses samples after reindexing.
    # Require a stronger proof before evaluating this snapshot independently.
    try:
        _check_surface(original, candidate)
    except ValueError as exc:
        guard["exact_indexed_surface"] = False
        data["after"] = _inspect(data["input_path"], session, contract)
        status = "failed" if data["after"]["status"] == "failed" else "needs_review"
        data.update(status=status, reason="repair_blocked", details=[str(exc)])
        return candidate
    guard["exact_indexed_surface"] = True
    snapshot = RepairSession(candidate, backend="numpy", policy=session.policy)
    result = data["after"] = _inspect(data["input_path"], snapshot, contract)
    if result["status"] != "ready":
        reason = (
            "checks_failed" if result["status"] == "failed" else "checks_incomplete"
        )
        data.update(status=result["status"], reason=reason)
        return candidate
    return _export(data, candidate, target, session.policy, contract)


def auto_repair(
    input_path,
    *,
    output_dir=None,
    acceptance=None,
    plan=None,
    requirements=None,
    expected_plan_id=None,
    profile="solid",
    mode="repair",
    language="en",
) -> dict:
    """Inspect a local STL, geometry NPZ or plain triangle OBJ in a new directory.

    Repair tries only cleanup and winding correction. A healthy input or an
    inspection needs no second mesh. Without declared requirements the verdict
    covers geometry alone, with no assumption about the intended CAD design.
    """
    from .visual_report import render_report

    if mode not in ("inspect", "repair"):
        raise ValueError("mode must be inspect or repair")
    if language not in ("en", "zh"):
        raise ValueError("language must be en or zh")
    if profile not in ("solid", "surface"):
        raise ValueError("profile must be solid or surface")
    from .plans import corrections, resolve_drawing

    acceptance, binding = resolve_drawing(
        acceptance, profile, plan, requirements, expected_plan_id
    )
    if binding.get("status") == "needs_review":
        return binding
    policy = RepairPolicy.for_profile(profile, allow_fill_holes=False)
    options = {} if acceptance is None else deepcopy(acceptance)
    contract = freeze_contract(options, policy)
    source = _local_path(input_path)
    extension = source.suffix.lower()
    if extension not in (".stl", ".npz", ".obj"):
        raise ValueError("Use STL, geometry NPZ or a plain triangle OBJ")
    if not source.is_file():
        raise ValueError(f"Input file does not exist: {source}")
    original = _read(source)
    session = RepairSession(original, backend="numpy", policy=policy)
    before = _inspect(source, session, contract)
    directory = _new_directory(source, output_dir)
    report_path = directory / "report.html"
    json_path = directory / "report.json"
    data = {
        "status": before["status"],
        "reason": "inspection",
        "details": [],
        "language": language,
        "input_path": str(source),
        "output_path": None,
        "report_path": str(report_path),
        "json_path": str(json_path),
        "mode": mode,
        "profile": profile,
        "acceptance": options,
        "scope": _scope(options),
        "operations": [],
        "guard": None,
        "export_verified": False,
        "before": before,
        "after": None,
    }
    after = None
    if mode == "repair":
        if before["status"] == "ready" and not before["topology"]["unused_vertices"]:
            data["reason"] = "already_ready"
        else:
            after = _repair(
                data, original, session, directory / f"repaired{extension}", contract
            )

    data.update(binding)
    if binding:
        data["cad_corrections"] = corrections(data["after"] or before, options)
    html = render_report(data, original, after)
    _local_path(directory)
    with json_path.open("x", encoding="utf-8") as stream:
        json.dump(data, stream, ensure_ascii=False, allow_nan=False, indent=2)
        stream.write("\n")
    with report_path.open("x", encoding="utf-8") as stream:
        stream.write(html)
    return data
