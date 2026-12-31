"""Opt-in, exact seam reconstruction for one static render primitive."""

from hashlib import sha256
import os
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from .glb_audit import _manifold, audit
from .glb_io import encode, parse


def _seam_map(part, boundary, groups, evidence):
    """Prove every merge from paired boundary endpoints, never proximity.

    The caller has checked closed, consistently paired grouped edges, one
    connected vertex link per grouped point, and clean source edge incidence.
    Consequently an edge of the grouped surface either already has both
    incident faces under the same render IDs, or has two boundary halfedges.
    The latter must refer to distinct render IDs on at least one endpoint.
    """
    ids = groups[boundary]
    flip = ids[:, 0] > ids[:, 1]
    aligned = boundary.copy()
    aligned[flip] = aligned[flip, ::-1]
    key = np.min(ids, axis=1).astype(np.int64) * len(groups) + np.max(ids, axis=1)
    order = key.argsort()
    keys = key[order]
    if (len(keys) % 2 or not np.array_equal(keys[::2], keys[1::2])
            or np.any(keys[1:-1:2] == keys[2::2])):
        return None, "unpaired_or_ambiguous_boundary"
    first, second = aligned[order[::2]], aligned[order[1::2]]
    uv = np.zeros(len(first), bool)
    normal = np.zeros_like(uv)
    xyz = part.attrs["POSITION"]
    # Never rely solely on rounded world-space equality after a transform.
    if not np.array_equal(xyz[first], xyz[second]):
        return None, "local_coordinates_differ"
    for name, values in part.attrs.items():
        if name == "NORMAL":
            normal |= (values[first] != values[second]).any(axis=(1, 2))
        elif name.startswith("TEXCOORD_"):
            uv |= (values[first] != values[second]).any(axis=(1, 2))
    unexplained = int((~(uv | normal)).sum())
    evidence.update(coverage="complete", checked_pairs=len(first),
                    uv_split=int(uv.sum()), normal_split=int(normal.sum()),
                    unclassified=unexplained)
    if unexplained:
        return None, "unclassified_seam"

    # A coincident interior vertex cannot be merged by this operation. Check
    # that the endpoint equivalence relation really generates the full mapping.
    a, b = first.ravel(), second.ravel()
    parent = np.arange(len(groups), dtype=np.int32)
    for _ in range(64):
        left, right = parent[a], parent[b]
        if np.array_equal(left, right):
            break
        np.minimum.at(parent, np.maximum(left, right), np.minimum(left, right))
        parent = parent[parent]
    else:
        return None, "mapping_budget"
    used = np.unique(part.faces)
    if len(np.unique(parent[used])) != len(np.unique(groups[used])):
        return None, "coincident_without_seam"
    mapped = parent[part.faces]
    for start in range(0, len(mapped), 65536):
        block = slice(start, start + 65536)
        if not np.array_equal(xyz[mapped[block]], xyz[part.faces[block]]):
            return None, "local_coordinates_differ"
    evidence["merged_vertices"] = int(len(used) - len(np.unique(mapped)))
    return mapped, None


def _geometry_payload(asset, mapped):
    """Preserve source positions and the transform chain without baking float32."""
    part = asset.parts[0]
    used, indices = np.unique(mapped, return_inverse=True)
    points = part.attrs["POSITION"][used].astype("<f4", copy=False)
    indices = indices.astype("<u4", copy=False).ravel()
    buf = points.tobytes() + indices.tobytes()
    keys = ("children", "matrix", "scale", "rotation", "translation", "mesh")
    nodes = [{k: n[k] for k in keys if k in n} for n in asset.header["nodes"]]
    doc = dict(
        asset={"version": "2.0", "generator": "Mesh Repair MCP"},
        scene=0, scenes=[{"nodes": asset.header["scenes"][0]["nodes"]}], nodes=nodes,
        meshes=[{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1}]}],
        buffers=[{"byteLength": len(buf)}],
        bufferViews=[
            dict(buffer=0, byteLength=points.nbytes, target=34962),
            dict(buffer=0, byteOffset=points.nbytes, byteLength=indices.nbytes, target=34963),
        ],
        accessors=[
            dict(bufferView=0, componentType=5126, type="VEC3", count=len(points),
                 min=points.min(axis=0).tolist(), max=points.max(axis=0).tolist()),
            dict(bufferView=1, componentType=5125, type="SCALAR", count=indices.size),
        ],
    )
    return encode(doc, buf)


def _stage(path, payload):
    with path.open("xb") as stream:
        stream.write(payload)
    saved = path.read_bytes()
    if saved != payload:
        raise ValueError("Copy changed during GLB write")
    return parse(saved), sha256(saved).hexdigest()


def _reopen_geometry(asset, mapped, stage, result, *, max_pairs=8):
    from .glb import _strict_verification

    reopened, digest = _stage(stage, _geometry_payload(asset, mapped))
    before, after = asset.parts[0], reopened.parts[0]
    if not np.array_equal(before.transform, after.transform):
        raise ValueError("Geometry copy changed the node transform")
    for name in ("POSITION", "world"):
        x, y = ((before.vertices, after.vertices) if name == "world"
                else (before.attrs[name], after.attrs[name]))
        if before.faces.shape != after.faces.shape:
            raise ValueError("Geometry copy changed the face count")
        for start in range(0, len(before.faces), 65536):
            block = slice(start, start + 65536)
            if not np.array_equal(x[before.faces[block]], y[after.faces[block]]):
                raise ValueError("Geometry copy changed triangle corners or order")
    readback, _ = audit(reopened)
    result["readback"] = dict(
        oriented_corners_equal=True, max_displacement=0.0,
        indexed=readback["indexed"], positions=readback["positions"],
    )
    if readback["risks"]:
        result["blockers"].append("geometry_readback_risks")
        return
    verification = _strict_verification(reopened, "geometry_copy", digest, max_pairs=max_pairs)
    result["verification"] = verification
    result["status"] = verification["status"]
    if verification["status"] != "ready":
        issue = ("vertex_links_failed" if verification["vertex_links"]["status"] != "pass"
                 else "self_intersections_" + verification["self_intersections"]["status"])
        result["blockers"].append(issue)


def _plan(asset, report, context, result, *, untangle=False):
    blockers = result["blockers"]
    raw, grouped = report["indexed"], report["positions"]
    if not raw["boundary"] and not untangle:
        blockers.append("no_indexed_boundary")
    for name, stats in (("indexed", raw), ("positions", grouped)):
        if stats["vertex_links"]["status"] != "complete":
            blockers.append(name + "_vertex_links_incomplete")
        for key in ("nonmanifold", "winding", "duplicates", "degenerate"):
            if stats[key]:
                blockers.append(name + "_" + key)
    if grouped["boundary"]:
        blockers.append("unpaired_boundary")
    if grouped["nonmanifold_vertices"]:
        blockers.append("grouped_vertex_defect")
    if blockers:
        return None
    mapped, reason = _seam_map(
        asset.parts[0], context["boundary"], context["groups"], result["seams"]
    )
    if reason:
        blockers.append(reason)
    return mapped


def geometry_copy(asset, original, source, directory, report, context, fix_image_types, written,
                  *, untangle=False):
    """Stage both artifacts. A failed geometry check never publishes the geometry."""
    from .glb import _read, _scope_blocker
    from .glb_render import render_payload

    result = dict(
        status="needs_review", scope="closed_geometry_copy", blockers=[],
        geometry_path=None, geometry_sha256=None, render_path=None, render_sha256=None,
        render=None, readback=None, verification=None,
        seams=dict(coverage="not_checked", checked_pairs=0),
        fix_image_types=fix_image_types,
    )
    if untangle:
        from .glb_untangle import MAX_PAIRS, propose

        repair = result["untangle"] = dict(status="not_attempted")
        result.update(review_geometry_path=None, review_render_path=None,
                      review_geometry_sha256=None, review_render_sha256=None)
    reason = _scope_blocker(asset, True)
    if reason:
        result["blockers"].append(reason)
        return result
    mapped = _plan(asset, report, context, result, untangle=untangle)
    with TemporaryDirectory(dir=directory) as temp:
        geometry = Path(temp) / "geometry.glb"
        render = Path(temp) / "render.glb"
        review_only = False
        adjusted = False
        if mapped is not None:
            _reopen_geometry(asset, mapped, geometry, result, max_pairs=MAX_PAIRS if untangle else 8)
        if untangle and result["status"] == "ready":
            repair.update(status="not_needed", before_pairs=0)
        if untangle and result["blockers"] == ["self_intersections_fail"]:
            before = result["verification"]
            proposal = propose(asset, before["self_intersections"], repair)
            if proposal is None:
                result["blockers"].append(repair["reason"])
            else:
                # Stage a fresh pair. Do not publish the intersecting input
                # geometry, even if other readback checks on it passed.
                new_asset, new_bytes = proposal
                stage = Path(temp) / "repaired.glb"
                retry = dict(status="failed", blockers=[], verification=None)
                _reopen_geometry(new_asset, mapped, stage, retry)
                if retry["status"] != "ready":
                    repair.update(status="failed", reason="geometry_recheck_failed")
                    result["blockers"].append(repair["reason"])
                else:
                    adjusted = True
                    asset, original, geometry = new_asset, new_bytes, stage
                    result.update(retry)
                    result["readback"]["reference"] = "adjusted_render"
                    review_only = not repair["metrics"]["passes"]
                    repair.update(status="needs_review" if review_only else "repaired", after_pairs=0)
                    if review_only:
                        result.update(status="needs_review", blockers=["fidelity_limit_exceeded"])
        paired = result["status"] == "ready" or review_only
        if not paired and not (fix_image_types and asset.image_mismatches):
            return result
        payload, evidence = render_payload(
            asset, original, mapped if paired else None, fix_image_types=fix_image_types
        )
        if adjusted:
            evidence.update(attributes_equal=False, non_position_attributes_equal=True,
                            position_changed=True)
        reopened, digest = _stage(render, payload)
        if paired and not _manifold(reopened):
            raise ValueError("Missing verified manifold mapping in render copy")
        if fix_image_types and reopened.image_mismatches:
            raise ValueError("Unresolved image declarations after readback")
        if sha256(_read(source)).hexdigest() != report["source_sha256"]:
            raise ValueError("Source changed during seam reconstruction")
        result["render"] = evidence
        for staged, key, checksum in (
            (render, "render", digest),
            (geometry, "geometry", (result["verification"] or {}).get("sha256")),
        ):
            if key == "geometry" and not paired:
                continue
            name = ("review-" if review_only else "") + key + ".glb"
            if review_only:
                key = "review_" + key
            target = directory / name
            os.link(staged, target)
            written.append(target)
            result[key + "_path"] = str(target)
            result[key + "_sha256"] = checksum
    return result
