"""One-file conservative mesh review with an independently checked export."""

from __future__ import annotations

from itertools import count
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import BadZipFile

from agentic_mesh import io as plain_io
from agentic_mesh.geometry import Surface
from agentic_mesh.blender import _sha

from .acceptance import evaluate, freeze_contract
from .cad import _file_acceptance, _scope, _summary
from .cleanup import cleanup_operations
from .core import RepairSession
from .io import load_mesh, save_mesh
from .models import MeshData, RepairPolicy
from .stl import check_stl, stl_encoding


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
        return load_mesh(path)
    except BadZipFile as exc:
        raise ValueError("Corrupt NPZ archive. Re-export the geometry file.") from exc


def _inspect(source, session, contract, reference=None):
    evidence = evaluate(None, 0, session, reference, contract)
    result = _summary(source, evidence)
    for name in ("unused_vertices", "duplicate_vertices"):
        result["topology"][name] = evidence["verification"]["metrics"]["topology"][name]
    return result


def _export(data, mesh, target, policy, contract, reference):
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
                data["stl_readback"] = check_stl(
                    mesh.vertices, mesh.faces, decoded, encoding=stl_encoding(staged)
                )
            elif decoded.fingerprint() != mesh.fingerprint():
                raise ValueError("Readback changed indexed geometry")
            readback = RepairSession(decoded, backend="numpy", policy=policy)
            checked = _inspect(data["input_path"], readback, contract, reference)
            if reference is not None:
                data["reference"]["readback_coverage"] = checked["coverage"]["surface_distance"]
            if checked["status"] != "ready":
                data.update(
                    status=checked["status"], reason="export_mismatch", after=checked
                )
                return decoded
            if target.suffix == ".stl" and not data["stl_readback"]["exact_coordinates"]:
                # The cleanup guard concerns in-memory positions. A rounded copy
                # can still pass topology, and can distort small features arbitrarily.
                data.update(
                    status="needs_review", reason="export_mismatch", after=checked,
                    details=["STL readback moved vertices relative to the repair candidate."],
                )
                return decoded
            if reference is not None:
                if checked["coverage"]["surface_distance"] != "exact_oriented_triangles":
                    data.update(status="needs_review", reason="export_mismatch", after=checked)
                    return decoded
                info = data["reference"]
                if _sha(_local_path(info["path"])) != info["sha256"]:
                    raise ValueError("Reference changed during verification")
            if _sha(_local_path(data["input_path"])) != data["input_sha256"]:
                raise ValueError("Input changed during verification")
            data["output_sha256"] = _sha(staged)
            os.link(staged, target)  # Fails atomically on a concurrent name collision.
    except (OSError, ValueError) as exc:
        data.pop("output_sha256", None)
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


def _repair(data, session, target, contract, reference):
    operations = cleanup_operations()
    event = session.apply_batch(operations)
    shape = event.get("shape_change", {})
    guard = data["guard"] = {
        "status": event["status"],
        "reasons": event.get("reasons", []),
        "shape_method": shape.get("method"),
        "exact_indexed_surface": shape.get("exact_indexed_surface"),
    }
    if not event["committed"]:
        data.update(status="failed", reason="repair_blocked", details=guard["reasons"])
        return None
    data["operations"] = [item["operation"] for item in operations]
    candidate = session.mesh
    if guard["exact_indexed_surface"] is not True:
        result = data["after"] = _inspect(data["input_path"], session, contract, reference)
        status = "failed" if result["status"] == "failed" else "needs_review"
        data.update(
            status=status, reason="repair_blocked",
            details=[shape.get("surface_error", "Missing indexed surface proof")],
        )
        return candidate
    if data.get("restore_missing"):
        from .restoration import restore_faces

        try:
            candidate, proof = restore_faces(candidate, reference, session.policy)
        except ValueError as exc:
            data.update(status="failed", reason="repair_blocked", details=[str(exc)])
            return None
        # Surface preservation above covers cleanup only. A separate proof
        # accounts for new faces and the original contract must pass again.
        guard["scope"] = "cleanup_only"
        data["restoration"] = proof
        data["operations"].append("restore_missing")
        session = RepairSession(candidate, backend="numpy", policy=session.policy)
    result = data["after"] = _inspect(data["input_path"], session, contract, reference)
    if reference is not None:
        data["reference"]["candidate_coverage"] = result["coverage"]["surface_distance"]
    if result["status"] != "ready":
        reason = (
            "checks_failed" if result["status"] == "failed" else "checks_incomplete"
        )
        data.update(status=result["status"], reason=reason)
        return candidate
    return _export(data, candidate, target, session.policy, contract, reference)


def _glb_result(report, source, mode, language):
    """Bind Auto outputs to one verified target. Keep the source verdict separate."""
    pair = report.get("geometry_copy")
    candidate = report["candidate"]
    status = report["delivery_status"]
    output = checksum = render = render_checksum = None
    operations = []
    details = []
    scope = "closed_indexed_geometry"
    if pair is not None:
        scope = "closed_geometry_copy"
        status = pair["status"]
        details = list(pair["blockers"])
        if status == "ready":
            if pair["render"]["image_mime_mismatches"]:
                status = "needs_review"
                details.append("image_mime_mismatch")
            else:
                output, checksum = pair["geometry_path"], pair["geometry_sha256"]
                render, render_checksum = pair["render_path"], pair["render_sha256"]
                operations.append("geometry_copy")
                if pair.get("untangle", {}).get("status") == "repaired":
                    operations.append("untangle")
                if pair["render"]["image_types_fixed"]:
                    operations.append("fix_image_types")
    elif candidate is not None and status == "ready":
        output, checksum = candidate["path"], candidate["sha256"]
        operations.append("index_cleanup")
    if mode == "inspect":
        reason = "inspection"
    elif status == "ready":
        reason = "repaired" if output else "already_ready"
    else:
        reason = "checks_failed" if status == "failed" else "checks_incomplete"
    report.update(
        glb_status=report["status"], status=status, reason=reason, mode=mode,
        language=language, details=details, operations=operations,
        input_path=str(source), input_sha256=report["source_sha256"],
        output_path=output, output_sha256=checksum, render_path=render,
        render_sha256=render_checksum, export_verified=output is not None,
        report_path=report["report_html"], json_path=report["report_json"],
        glb_scope=report["scope"], scope=scope,
    )


def auto_repair(
    input_path,
    *,
    output_dir=None,
    reference_path=None,
    restore_missing=False,
    acceptance=None,
    plan=None,
    requirements=None,
    expected_plan_id=None,
    profile="solid",
    mode="repair",
    language="en",
    geometry_copy=False,
    untangle=False,
    fix_image_types=False,
) -> dict:
    """Inspect a local STL, geometry NPZ, plain triangle OBJ or static GLB.

    GLB runs strict checks unless a separate geometry copy is requested.
    Explicit untangle implies geometry_copy and permits bounded local motion.
    CAD contracts and reference operations are unavailable for GLB.

    Default repair tries cleanup and winding correction. Only explicit
    restore_missing permits adding faces from an independently checked solid.
    Healthy inputs and inspections need no second mesh. Without declared
    requirements the verdict
    covers geometry alone, with no assumption about the intended CAD design.
    """
    from .visual_report import render_report

    if mode not in ("inspect", "repair"):
        raise ValueError("mode must be inspect or repair")
    if language not in ("en", "zh"):
        raise ValueError("language must be en or zh")
    if profile not in ("solid", "surface"):
        raise ValueError("profile must be solid or surface")
    if type(restore_missing) is not bool:
        raise ValueError("restore_missing must be a boolean")
    if restore_missing and (reference_path is None or mode != "repair" or profile != "solid"):
        raise ValueError("restore_missing requires a reference, repair mode and the solid profile")
    if any(type(flag) is not bool for flag in (geometry_copy, untangle, fix_image_types)):
        raise ValueError("geometry_copy, untangle and fix_image_types must be booleans")
    source = _local_path(input_path)
    extension = source.suffix.lower()
    if extension == ".glb":
        from .glb import run_glb

        if profile != "solid" or any(value is not None for value in (
            reference_path, acceptance, plan, requirements, expected_plan_id
        )):
            raise ValueError("GLB Auto cannot verify CAD constraints, references or a surface profile")
        paired = geometry_copy or untangle
        if mode == "inspect" and (paired or fix_image_types):
            raise ValueError("GLB copy options require repair mode")
        return run_glb(
            source, output_dir, lang=language, strict=not paired,
            repair=mode == "repair" and not paired, geometry_copy=paired,
            untangle=untangle, fix_image_types=fix_image_types, _auto_mode=mode,
        )
    if geometry_copy or untangle or fix_image_types:
        raise ValueError("geometry_copy, untangle and fix_image_types require a GLB input")
    from .plans import corrections, resolve_drawing

    acceptance, binding = resolve_drawing(
        acceptance, profile, plan, requirements, expected_plan_id
    )
    if binding.get("status") == "needs_review":
        return binding
    policy = RepairPolicy.for_profile(profile, allow_fill_holes=False)
    if extension not in (".stl", ".npz", ".obj"):
        raise ValueError("Use STL, geometry NPZ or a plain triangle OBJ")
    if not source.is_file():
        raise ValueError(f"Input file does not exist: {source}")
    reference = None
    reference_info = None
    path = None
    if reference_path is not None:
        path = _local_path(reference_path)
        if path.suffix.lower() not in (".stl", ".npz", ".obj") or not path.is_file():
            raise ValueError("Provide an existing local STL, geometry NPZ or plain triangle OBJ reference")
    options = _file_acceptance(acceptance, source, path)
    if path is not None:
        reference_digest = _sha(path)
        reference = _read(path)
        reference_info = {
            "path": str(path), "fingerprint": reference.fingerprint(), "sha256": reference_digest
        }
    contract = freeze_contract(options, policy)
    source_digest = _sha(source)
    original = _read(source)
    session = RepairSession(original, backend="numpy", policy=policy)
    before = _inspect(source, session, contract, reference)
    if restore_missing:
        # Never use the reference as its own evidence for deviation checks.
        absolute = {k: v for k, v in contract.items()
                    if k not in ("max_surface_distance", "max_normal_angle_degrees")}
        reference_info["inspection"] = _inspect(
            path, RepairSession(reference, backend="numpy", policy=policy), absolute
        )
    directory = _new_directory(source, output_dir)
    report_path = directory / "report.html"
    json_path = directory / "report.json"
    data = {
        "status": before["status"],
        "reason": "inspection",
        "details": [],
        "language": language,
        "input_path": str(source),
        "input_sha256": source_digest,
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
    if reference is not None:
        data.update(reference=reference_info, restore_missing=restore_missing)
        reference_info["input_coverage"] = before["coverage"]["surface_distance"]
    after = None
    if mode == "repair":
        if restore_missing and reference_info["inspection"]["status"] != "ready":
            inspection = reference_info["inspection"]
            reasons = inspection["failed_checks"] + inspection["unknown_checks"] + inspection["review_reasons"]
            data.update(
                status="failed" if "failed" in (before["status"], inspection["status"]) else "needs_review",
                reason="repair_blocked",
                details=["Reference is not ready: " + ", ".join(reasons)],
            )
        elif before["status"] == "ready" and not before["topology"]["unused_vertices"]:
            if (_sha(_local_path(source)) != source_digest or
                    reference is not None and _sha(_local_path(path)) != reference_digest):
                data.update(status="failed", reason="repair_blocked",
                            details=["Input or reference changed during verification"])
            else:
                data["reason"] = "already_ready"
        else:
            after = _repair(
                data, session, directory / f"repaired{extension}", contract, reference
            )

    data["face_changes"] = None
    if after is not None:
        from .face_changes import compare_faces

        data["face_changes"] = compare_faces(
            original, after, csv_dir=_local_path(directory), match_indices=False
        )
        data["face_changes"]["target"] = (
            "verified_export" if data["export_verified"] else "withheld_candidate"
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
