"""Static GLB QA, index cleanup and optional verified geometry copies."""

from __future__ import annotations

import argparse
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import numpy as np

from .auto_repair import _local_path, _new_directory
from .glb_audit import _degenerate, audit, indexed_scene, vertex_changes
from .glb_faces import CSV_NAME, face_changes, verify_index_order
from .glb_io import MAX_BYTES, encode, parse
from .glb_report import render
from .glb_review import regression, supported_extensions
from .models import MeshData
from .verification import triangle_intersections


def _read(path):
    if not path.is_file() or path.stat().st_size > MAX_BYTES:
        raise ValueError("Expected a local GLB file up to 256 MiB")
    with path.open("rb") as stream:
        data = stream.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("GLB file exceeds 256 MiB")
    return data


def _retained(faces):
    # Discard repeated-index triangles and same-orientation duplicates only.
    ordered = np.sort(faces, axis=1)
    keep = (ordered[:, 0] != ordered[:, 1]) & (ordered[:, 1] != ordered[:, 2])
    valid = faces[keep]
    if not len(valid):
        return valid
    rotated = np.take_along_axis(
        valid, (valid.argmin(axis=1)[:, None] + np.arange(3)) % 3, axis=1
    )
    _, first = np.unique(rotated.view("V12"), return_index=True)
    return valid[np.sort(first)]


def _patch(asset, kept):
    # Point to a fresh index accessor. No original byte or shared view is edited.
    h = deepcopy(asset.header)
    buf = bytes(asset.binary)
    buf += bytes(-len(buf) % 4)
    new_indices = kept.astype("<u4").tobytes()
    h["bufferViews"].append(
        dict(buffer=0, byteOffset=len(buf), byteLength=len(new_indices), target=34963)
    )
    h["accessors"].append(
        dict(
            bufferView=len(h["bufferViews"]) - 1,
            componentType=5125,
            count=kept.size,
            type="SCALAR",
        )
    )
    h["meshes"][0]["primitives"][0]["indices"] = len(h["accessors"]) - 1
    h["buffers"][0]["byteLength"] = len(buf) + len(new_indices)
    return encode(h, buf + new_indices)


def _verify_copy(original, restored, kept, *, review=False):
    before = original.parts[0]
    after = restored.parts[0]
    # Undo the three permitted metadata changes and require full JSON equality.
    h = deepcopy(restored.header)
    h["accessors"].pop()
    h["bufferViews"].pop()
    h["buffers"][0]["byteLength"] = len(original.binary)
    h["meshes"][0]["primitives"][0]["indices"] = original.header["meshes"][0][
        "primitives"
    ][0]["indices"]
    if (
        h != original.header
        or restored.binary[: len(original.binary)] != original.binary
        or not np.array_equal(after.faces, kept)
        or not np.array_equal(before.vertices, after.vertices)
        or any(
            not np.array_equal(before.attrs[k], after.attrs[k]) for k in before.attrs
        )
    ):
        raise ValueError(
            "GLB readback changed the surface, metadata or attribute payload"
        )
    removed, twin = verify_index_order(before, after, review=review)
    copy_ids = {}
    result, _ = audit(restored, defect_ids=copy_ids)
    return result, removed, twin, copy_ids


def _pinched_vertices(faces, vertex_count):
    """Count disconnected rings after the closed, oriented edge check."""
    # Each corner at a has an outgoing edge (a,b) and incoming edge (c,a).
    # Match (a,b) to the corner at a on the opposite face with edge (b,a).
    origins = faces.ravel()
    prefix = origins.astype(np.int64) * vertex_count
    outgoing = prefix + np.roll(faces, -1, axis=1).ravel()
    incoming = prefix + np.roll(faces, 1, axis=1).ravel()
    left, right = outgoing.argsort(), incoming.argsort()
    if not np.array_equal(outgoing[left], incoming[right]):
        raise ValueError("Vertex links require consistently paired edges")
    neighbor = np.empty(len(origins), dtype=np.int32)
    neighbor[left] = right
    del prefix, outgoing, incoming, left, right
    # Double the distance traversed each step. Every cycle elects its lowest
    # corner index, even when multiple closed shells share one vertex.
    corners = np.arange(len(origins), dtype=np.int32)
    leaders = corners
    for _ in range(int(np.bincount(origins).max()).bit_length()):
        leaders = np.minimum(leaders, leaders[neighbor])
        neighbor = neighbor[neighbor]
    rings = np.bincount(origins[leaders == corners])
    return int(np.count_nonzero(rings > 1))


def _strict_verification(asset, target, digest, *, max_pairs=8):
    # Only called after both topology views have cleared their scoped checks.
    vertices, faces = indexed_scene(asset)
    pinched = _pinched_vertices(faces, len(vertices))
    # A high-resolution closed surface already has millions of adjacent
    # pairs. Scale the broad-phase allowance only. The existing clipping
    # limit still bounds dense or pathological inputs.
    checks = triangle_intersections(
        MeshData(vertices, faces),
        max_pairs=max_pairs,
        max_broadphase_tests=min(64_000_000, max(2_000_000, 24 * len(faces))),
    )
    if checks["violation_count_at_least"]:
        checks["status"] = "fail"
    elif checks["coverage"] == "complete_float" and checks["search_complete"]:
        checks["status"] = "pass"
    else:
        checks["status"] = "unknown"
    if pinched or checks["status"] == "fail":
        status = "failed"
    elif checks["status"] != "pass" or asset.image_mismatches:
        status = "needs_review"
    else:
        status = "ready"
    return dict(
        target=target,
        sha256=digest,
        status=status,
        vertex_links=dict(
            status="fail" if pinched else "pass", non_manifold_vertices=pinched
        ),
        self_intersections=checks,
    )


def _scope_blocker(asset, review):
    h = asset.header
    part = asset.parts[0]
    mesh = h["meshes"][part.mesh]
    prim = mesh["primitives"][part.primitive]
    if (
        len(asset.parts) != 1
        or len(h["meshes"]) != 1
        or len(h["scenes"]) != 1
        or len(mesh["primitives"]) != 1
        or "indices" not in prim
        or sum("mesh" in n for n in h["nodes"]) != 1
        or mesh.get("extensions")
        or prim.get("extensions")
        or (not review and (h.get("extensionsUsed") or h.get("extensionsRequired")))
        or (review and not supported_extensions(asset))
        or np.linalg.det(part.transform[:3, :3]) < 0
    ):
        return "unsupported_repair_scope"
    if (
        part.material is not None
        and h["materials"][part.material].get("alphaMode", "OPAQUE") != "OPAQUE"
    ):
        return "alpha_material"
    return None


def _review_faces(part):
    # POSITION stores local float32 coordinates. Only exact zeros under the
    # float64 cross product qualify. Never use a welded or world-space view.
    return _retained(part.faces[~_degenerate(part.attrs["POSITION"], part.faces)])


def _review_eligible(asset, report):
    stats = report["indexed"]
    if not (stats["degenerate"] or stats["duplicates"]) or _scope_blocker(asset, True):
        return False
    # Duplicates in the audit may be opposite-winding pairs. A world-space
    # zero may still have positive area locally. Neither is an eligible edit.
    part = asset.parts[0]
    if stats["degenerate"]:
        zeros = (
            stats["degenerate"]
            if np.array_equal(part.transform, np.eye(4))
            else int(_degenerate(part.attrs["POSITION"], part.faces).sum())
        )
        if zeros:
            return zeros < len(part.faces)
    return bool(stats["duplicates"] and len(_retained(part.faces)) < len(part.faces))


def _candidate(asset, directory, strict, report, review, source_hash, source_ids):
    blocker = _scope_blocker(asset, review)
    if blocker:
        return None, blocker, None
    part = asset.parts[0]
    kept = _review_faces(part) if review else _retained(part.faces)
    if not len(kept) or len(kept) == len(part.faces):
        return None, "no_safe_index_cleanup", None
    with TemporaryDirectory(dir=directory) as temp:
        stage = Path(temp) / "staged.glb"
        payload = _patch(asset, kept)
        with stage.open("xb") as stream:
            stream.write(payload)
        saved = _read(stage)
        if saved != payload:
            raise ValueError("GLB candidate changed during write")
        restored = parse(saved)
        checked, removed, twin, copy_ids = _verify_copy(
            asset, restored, kept, review=review
        )
        # The copy verifier requires byte-identical attributes, identical
        # transforms and unchanged vertex order. Each view has stable IDs.
        changes_by_view = {
            view: vertex_changes(source_ids[view], copy_ids[view])[0]
            for view in ("indexed", "positions")
        }
        report["vertex_changes"]["copy"] = changes_by_view
        if review:
            worse = regression(report, checked, changes_by_view)
            if worse:
                return None, worse, None
        elif any(d["verification_coverage"] != "complete" for d in changes_by_view.values()):
            return None, "incomplete_vertex_comparison", None
        elif checked["risks"]:
            return None, "unresolved_" + checked["risks"][0], None
        digest = sha256(saved).hexdigest()
        verification = None
        if strict:
            verification = _strict_verification(restored, "candidate", digest)
            if verification["status"] != "ready":
                return None, "strict_" + verification["status"], verification
        changes = face_changes(
            part,
            removed,
            twin,
            review=review,
            source_hash=source_hash,
            copy_hash=digest,
            stage=stage.parent,
            directory=directory,
        )
        target = directory / "candidate.glb"
        if changes["csv_path"]:
            os.link(stage.parent / CSV_NAME, directory / CSV_NAME)
        try:
            os.link(stage, target)
        except OSError:
            if changes["csv_path"]:
                (directory / CSV_NAME).unlink(missing_ok=True)
            raise
    candidate = dict(
        path=str(target),
        sha256=digest,
        removed_faces=len(removed),
        face_changes=changes,
        review_required=True,
        readback=dict(
            indexed=checked["indexed"],
            positions=checked["positions"],
            retained_oriented_indices_equal=True,
            index_order_verified=True,
            all_vertex_attributes_equal=True,
            material_metadata_equal=True,
            original_bin_prefix_equal=True,
            embedded_images_equal=True,
        ),
    )
    if review:
        residual = list(checked["risks"])
        if restored.image_mismatches:
            residual.append("image_mime_mismatch")
        candidate.update(
            residual_risks=residual,
            removed_zero_area=changes["removed_by_reason"]["zero_area"],
            removed_duplicates=changes["removed_by_reason"]["duplicate"],
        )
        candidate["readback"]["topology_nonregression"] = True
    else:
        candidate["readback"]["oriented_triangle_set_equal"] = True
    return candidate, None, verification


def run_glb(
    input_path, out_dir=None, *, repair=False, strict=False, review=False, lang="en",
    geometry_copy=False, fix_image_types=False, untangle=False, _auto_mode=None,
):
    """Inspect a local static GLB. No mode publishes a production-ready artifact."""
    if type(repair) is not bool or type(strict) is not bool or lang not in ("en", "zh"):
        raise ValueError(
            "Expected boolean repair and strict flags and en or zh language"
        )
    if type(review) is not bool:
        raise ValueError("Expected a boolean review flag")
    if review and strict:
        raise ValueError("review and strict are mutually exclusive")
    if type(geometry_copy) is not bool or type(fix_image_types) is not bool:
        raise ValueError("Expected boolean geometry_copy and fix_image_types flags")
    if geometry_copy and (repair or review or strict):
        raise ValueError("geometry_copy is a separate workflow from repair, review and strict")
    if type(untangle) is not bool or (untangle and not geometry_copy):
        raise ValueError("untangle must be boolean and requires geometry_copy")
    if fix_image_types and not geometry_copy:
        raise ValueError("fix_image_types requires geometry_copy")
    repair = repair or review
    source = _local_path(input_path)
    if source.suffix.lower() != ".glb":
        raise ValueError("Use a local .glb input")
    asset_bytes = _read(source)
    digest = sha256(asset_bytes).hexdigest()
    try:
        asset = parse(asset_bytes)
    except ValueError as exc:
        if _auto_mode is None:
            raise
        from .cad import GLB_GUIDANCE

        raise ValueError(f"{exc} Re-export a supported static triangle GLB. {GLB_GUIDANCE}") from exc
    source_ids = {} if repair else None
    context = {} if geometry_copy else None
    report, preview = audit(asset, defect_ids=source_ids, seam_context=context)
    risks = report["risks"]
    status = "pass"
    if risks:
        status = (
            "failed"
            if any(
                k in risks
                for k in (
                    "duplicates",
                    "degenerate",
                    "nonmanifold",
                    "winding",
                    "indexed_nonmanifold_vertices",
                )
            )
            else "needs_review"
        )
    directory = _new_directory(source, out_dir)
    json_path = directory / "report.json"
    html_path = directory / "report.html"
    candidate = reason = verification = None
    written = []
    try:
        if repair:
            if status == "failed" and (
                not review
                or report["indexed"]["degenerate"]
                or report["indexed"]["duplicates"]
            ):
                candidate, reason, verification = _candidate(
                    asset, directory, strict, report, review, digest, source_ids
                )
            else:
                reason = "no_index_defect"
        # Preserve the independent closed-ring and intersection checks on
        # assets that previously passed the edge gate, even for a known pinch.
        if strict and set(risks) <= {
            "indexed_nonmanifold_vertices",
            "positions_nonmanifold_vertices",
        }:
            verification = _strict_verification(asset, "source", digest)
            if risks:  # A second check may never override known vertex defects.
                verification["status"] = "failed"
        delivery = "failed" if status == "failed" and not candidate else "needs_review"
        not_checked = ["rendered_appearance", "design_intent", "printability"]
        if verification:
            delivery = verification["status"]
        else:
            not_checked = ["self_intersections", "strict_vertex_links", *not_checked]
        for view in ("indexed", "positions"):
            if report[view]["nonmanifold_vertices"] is None:
                not_checked.append(view + "_vertex_links")
        if sha256(_read(source)).hexdigest() != digest:
            raise ValueError("Source changed during GLB inspection")
        report.update(
            schema_version=1,
            source_sha256=digest,
            source_name=source.name,
            status="repaired" if candidate else status,
            source_status=status,
            scope="static_triangle_edge_incidence_vertex_links_and_index_cleanup",
            strict=strict,
            review=review,
            review_eligible=not geometry_copy
            and not repair
            and not strict
            and _review_eligible(asset, report),
            delivery_scope="index_cleanup_review"
            if review
            else "closed_indexed_geometry",
            delivery_status=delivery,
            verification=verification,
            not_checked=not_checked,
            repair_requested=repair,
            withheld_reason=reason,
            candidate=candidate,
            report_json=str(json_path),
            report_html=str(html_path),
        )
        if candidate:
            sample = [e["vertex_ids"] for e in candidate["face_changes"]["rows"]]
            preview["removed"] = asset.parts[0].vertices[sample]
        if geometry_copy:
            from .glb_geometry import geometry_copy as build_copy

            report["geometry_copy"] = build_copy(
                asset, asset_bytes, source, directory, report, context, fix_image_types, written,
                untangle=untangle,
            )
            if sha256(_read(source)).hexdigest() != digest:
                raise ValueError("Source changed during seam verification")
        if _auto_mode is not None:
            from .auto_repair import _glb_result

            _glb_result(report, source, _auto_mode, lang)
        html = render(report, preview, lang)
        with json_path.open("x", encoding="utf-8") as stream:
            written.append(json_path)
            json.dump(report, stream, indent=2, allow_nan=False)
            stream.write("\n")
        with html_path.open("x", encoding="utf-8") as stream:
            written.append(html_path)
            stream.write(html)
    except Exception:
        for created in written:
            created.unlink(missing_ok=True)
        if candidate:
            (directory / "candidate.glb").unlink(missing_ok=True)
            if candidate["face_changes"]["csv_path"]:
                (directory / CSV_NAME).unlink(missing_ok=True)
        raise
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="mesh-repair glb",
        description="Audit static GLB topology and seams without welding.",
    )
    parser.add_argument("input")
    parser.add_argument(
        "--out-dir", help="Fresh output directory (default: sibling review folder)"
    )
    parser.add_argument(
        "--repair", action="store_true", help="Try conservative cleanup and withhold copies with remaining flags"
    )
    parser.add_argument(
        "--review",
        action="store_true",
        help="Write an index-cleanup copy for human review. Preserve existing seams and report residual risks. Incompatible with --strict.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Require closed geometry, manifold vertex links and a complete intersection check",
    )
    parser.add_argument(
        "--geometry-copy", action="store_true",
        help="Verify all split boundaries and write separate render and closed geometry GLBs",
    )
    parser.add_argument(
        "--untangle", action="store_true",
        help="With --geometry-copy, attempt bounded local crossing repair on a copy. Requires the untangle extra.",
    )
    parser.add_argument(
        "--fix-image-types", action="store_true",
        help="With --geometry-copy, correct verified JPEG/PNG declarations using Pillow",
    )
    parser.add_argument("--lang", choices=("en", "zh"), default="en")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        result = run_glb(
            args.input,
            args.out_dir,
            repair=args.repair,
            strict=args.strict,
            review=args.review,
            geometry_copy=args.geometry_copy,
            untangle=args.untangle,
            fix_image_types=args.fix_image_types,
            lang=args.lang,
        )
    except (ValueError, OSError) as exc:
        if args.json:
            print(json.dumps({"status": "error", "error": str(exc)}))
        else:
            print(f"GLB error: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(result, allow_nan=False))
    elif args.geometry_copy:
        print("Source:", result["source_status"], "·", result["report_html"])
    else:
        print(
            f"{result['status']} · geometry: {result['delivery_status']} · {result['report_html']}"
        )
        if result["candidate"]:
            print("Review only:", result["candidate"]["path"])
    if args.geometry_copy:
        pair = result["geometry_copy"]
        if not args.json:
            print("Geometry copy:", pair["status"], pair["geometry_path"] or ", ".join(pair["blockers"]))
            if pair.get("review_geometry_path"):
                print("Review only:", pair["review_geometry_path"], pair["review_render_path"])
            if pair["render_path"]:
                print("Render copy:", pair["render_path"])
        return 0 if pair["status"] == "ready" else 1
    if args.strict:
        return 0 if result["delivery_status"] == "ready" else 1
    return 0 if result["status"] in ("pass", "repaired") else 1


if __name__ == "__main__":
    raise SystemExit(main())
