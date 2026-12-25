"""Read-only static GLB QA and optional index-only repair on a reviewed copy."""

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
from .glb_audit import audit
from .glb_io import MAX_BYTES, encode, parse
from .glb_report import render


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


def _oriented_keys(faces):
    """Independent of the rotation-based cleanup. Preserve orientation via parity."""
    a, b, c = faces.T
    keep = (a != b) & (b != c) & (c != a)
    odd = ((a > b) ^ (a > c) ^ (b > c))[keep]
    keys = np.sort(faces[keep], axis=1)
    keys[odd, :2] = keys[odd, 1::-1]
    return np.unique(np.ascontiguousarray(keys, dtype="<i4").view("V12"))


def _verify_copy(original, restored, kept):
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
        or not np.array_equal(_oriented_keys(before.faces), _oriented_keys(after.faces))
        or not np.array_equal(before.vertices, after.vertices)
        or any(
            not np.array_equal(before.attrs[k], after.attrs[k]) for k in before.attrs
        )
    ):
        raise ValueError(
            "GLB readback changed the surface, metadata or attribute payload"
        )
    result, _ = audit(restored)
    return result


def _candidate(asset, directory):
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
        or h.get("extensionsUsed")
        or h.get("extensionsRequired")
        or np.linalg.det(part.transform[:3, :3]) < 0
    ):
        return None, "unsupported_repair_scope"
    if (
        part.material is not None
        and h["materials"][part.material].get("alphaMode", "OPAQUE") != "OPAQUE"
    ):
        return None, "alpha_material"
    kept = _retained(part.faces)
    if not len(kept) or len(kept) == len(part.faces):
        return None, "no_safe_index_cleanup"
    with TemporaryDirectory(dir=directory) as temp:
        stage = Path(temp) / "staged.glb"
        payload = _patch(asset, kept)
        stage.write_bytes(payload)
        saved = _read(stage)
        if saved != payload:
            raise ValueError("GLB candidate changed during write")
        restored = parse(saved)
        checked = _verify_copy(asset, restored, kept)
        if checked["risks"]:
            return None, "unresolved_" + checked["risks"][0]
        target = directory / "candidate.glb"
        os.link(stage, target)
    return dict(
        path=str(target),
        sha256=sha256(saved).hexdigest(),
        removed_faces=len(part.faces) - len(kept),
        review_required=True,
        readback=dict(
            indexed=checked["indexed"],
            positions=checked["positions"],
            retained_oriented_indices_equal=True,
            oriented_triangle_set_equal=True,
            all_vertex_attributes_equal=True,
            material_metadata_equal=True,
            original_bin_prefix_equal=True,
            embedded_images_equal=True,
        ),
    ), None


def run_glb(input_path, out_dir=None, *, repair=False, lang="en"):
    """Inspect a local static GLB. No mode publishes a production-ready artifact."""
    if type(repair) is not bool or lang not in ("en", "zh"):
        raise ValueError("Expected a boolean repair flag and en or zh language")
    source = _local_path(input_path)
    if source.suffix.lower() != ".glb":
        raise ValueError("Use a local .glb input")
    asset_bytes = _read(source)
    digest = sha256(asset_bytes).hexdigest()
    asset = parse(asset_bytes)
    report, preview = audit(asset)
    risks = report["risks"]
    status = "pass"
    if risks:
        status = (
            "failed"
            if any(
                k in risks
                for k in ("duplicates", "degenerate", "nonmanifold", "winding")
            )
            else "needs_review"
        )
    directory = _new_directory(source, out_dir)
    json_path = directory / "report.json"
    html_path = directory / "report.html"
    candidate = reason = None
    try:
        if repair:
            if status == "failed":
                candidate, reason = _candidate(asset, directory)
            else:
                reason = "no_index_defect"
        if sha256(_read(source)).hexdigest() != digest:
            raise ValueError("Source changed during GLB inspection")
        report.update(
            schema_version=1,
            source_sha256=digest,
            source_name=source.name,
            status="repaired" if candidate else status,
            source_status=status,
            scope="static_triangle_edge_incidence_and_index_cleanup",
            not_checked=[
                "self_intersections",
                "vertex_links",
                "rendered_appearance",
                "design_intent",
                "printability",
            ],
            repair_requested=repair,
            withheld_reason=reason,
            candidate=candidate,
            report_json=str(json_path),
            report_html=str(html_path),
        )
        html = render(report, preview, lang)
        with json_path.open("x", encoding="utf-8") as stream:
            json.dump(report, stream, indent=2, allow_nan=False)
            stream.write("\n")
        with html_path.open("x", encoding="utf-8") as stream:
            stream.write(html)
    except Exception:
        if candidate:
            (directory / "candidate.glb").unlink(missing_ok=True)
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
        "--repair", action="store_true", help="Try index cleanup on a new review copy"
    )
    parser.add_argument("--lang", choices=("en", "zh"), default="en")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        result = run_glb(args.input, args.out_dir, repair=args.repair, lang=args.lang)
    except (ValueError, OSError) as exc:
        if args.json:
            print(json.dumps({"status": "error", "error": str(exc)}))
        else:
            print(f"GLB error: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(result, allow_nan=False))
    else:
        print(f"{result['status']} · {result['report_html']}")
        if result["candidate"]:
            print("Review only:", result["candidate"]["path"])
    return 0 if result["status"] in ("pass", "repaired") else 1


if __name__ == "__main__":
    raise SystemExit(main())
