"""Index and exact-coordinate views. Never use a merged view for writing."""

from __future__ import annotations

import numpy as np


def _degenerate(vertices, faces):
    # Keep peak temporary space bounded on multi-million triangle models.
    bad = np.empty(len(faces), bool)
    for start in range(0, len(faces), 65536):
        sub = faces[start : start + 65536]
        a, b, c = (vertices[sub[:, i]].astype(np.float64, copy=False) for i in range(3))
        bad[start : start + len(sub)] = (np.cross(b - a, c - a) == 0).all(axis=1)
    return bad


# The parser allows 8M triangles. Bound the extra sort permutation and
# corner-component workspace independently of the existing edge audit.
_MAX_LINK_FACES = 4_000_000


def _vertex_defects(origins, order, double, multi, n):
    """Find bad links in the nonzero-area triangle multiset, ignoring winding.

    A corner at v is one edge of its link. A mesh edge (v,w) is a link
    node of degree equal to its triangle incidence. Mark degree >2 at both
    endpoints immediately. Else the link is a union of paths and cycles,
    so it suffices to count connected components of corners at each v.
    """
    bad = np.zeros(n, dtype=bool)
    bad[multi] = True

    # Pair the two face corners at each endpoint of every double edge.
    # Match by vertex ID even when the faces traverse it in the same direction.
    def endpoints(ids):
        nxt = ids + 1 - 3 * (ids % 3 == 2).astype(np.int32)
        flip = origins[ids] > origins[nxt]
        return np.concatenate((np.where(flip, nxt, ids), np.where(flip, ids, nxt)))

    left = endpoints(order[double])
    right = endpoints(order[double + 1])
    corners = np.arange(len(origins), dtype=np.int32)
    parent = corners.copy()
    # Concurrent unions only point to lower IDs. Compress before discarding
    # resolved pairs. Stop conservatively on an adversarial work overrun.
    for _ in range(64):
        if not len(left):
            break
        np.minimum.at(parent, np.maximum(left, right), np.minimum(left, right))
        while True:
            shorter = parent[parent]
            if np.array_equal(shorter, parent):
                break
            parent = shorter
        left, right = parent[left], parent[right]
        keep = left != right
        left, right = left[keep], right[keep]
    if len(left):
        return None
    roots = origins[parent == corners]
    bad |= np.bincount(roots, minlength=n) > 1
    return np.flatnonzero(bad)


def _metrics(vertices, faces, local_bad=None, *, links=False):
    n = len(vertices)
    order = np.sort(faces, axis=1)
    if n < 2**21:
        x, y, z = order.T
        keys = (x.astype(np.uint64) * n + y.astype(np.uint64)) * n + z.astype(np.uint64)
    else:
        keys = order.copy(order="C").view("V12")
    duplicates = len(faces) - len(np.unique(keys))
    del order, keys
    bad = _degenerate(vertices, faces)
    if local_bad is not None:
        bad |= local_bad
    i = faces[~bad].reshape(-1)
    j = np.roll(i.reshape(-1, 3), -1, axis=1).ravel()
    # Low bit encodes direction. Equal undirected keys sort together.
    edges = (np.minimum(i, j).astype(np.int64) * n + np.maximum(i, j)) * 2 + (i < j)
    del j
    reason = None
    permutation = None
    if links and len(i) // 3 > _MAX_LINK_FACES:
        reason = "face_budget"
    elif links:
        try:
            permutation = edges.argsort().astype(np.int32)
            edges = edges[permutation]
        except MemoryError:
            permutation = None
            reason = "memory_limit"
    if permutation is None:
        edges.sort()
    same = edges[1:] == edges[:-1]
    edges >>= 1
    starts = np.r_[0, 1 + np.flatnonzero(edges[1:] != edges[:-1])]
    count = np.diff(np.r_[starts, len(edges)])
    double = starts[count == 2]
    winding = int(same[double].sum())

    def pairs(keys):
        return np.column_stack([keys // n, keys % n]).astype(np.int32)

    boundary = pairs(edges[starts[count == 1]])
    multi = pairs(edges[starts[count > 2]])
    stats = dict(
        vertices=n,
        faces=len(faces),
        duplicates=duplicates,
        degenerate=int(bad.sum()),
        boundary=len(boundary),
        nonmanifold=len(multi),
        winding=winding,
    )
    del edges, same, starts, count
    defects = None
    if permutation is not None:
        try:
            defects = _vertex_defects(i, permutation, double, multi, n)
            if defects is None:
                reason = "work_budget"
        except MemoryError:
            reason = "memory_limit"
    if links:
        stats["nonmanifold_vertices"] = None if defects is None else len(defects)
        stats["vertex_links"] = dict(
            status="incomplete" if reason else "complete", reason=reason
        )
    return stats, boundary, multi, defects


def _sample(values, n):
    if len(values) <= n:
        return values
    return values[np.linspace(0, len(values) - 1, n, dtype=int)]


def _seams(parts, edges, mapping):
    """Sample only unambiguous pairs of coincident indexed boundary edges."""
    groups = mapping[edges]
    swap = groups[:, 0] > groups[:, 1]
    aligned = edges.copy()
    aligned[swap] = edges[swap, ::-1]
    keys = groups.min(axis=1).astype(np.int64) * len(mapping) + groups.max(axis=1)
    order = keys.argsort(kind="stable")
    sorted_keys = keys[order]
    starts = np.r_[0, 1 + np.flatnonzero(sorted_keys[1:] != sorted_keys[:-1])]
    size = np.diff(np.r_[starts, len(keys)])
    paired = starts[size == 2]
    sample = _sample(paired, 1024)
    evidence = dict(
        paired_boundaries=len(paired),
        sampled_pairs=len(sample),
        uv_split=0,
        normal_split=0,
        material_split=0,
        primitive_split=0,
        node_split=0,
        unclassified=0,
        examples=[],
    )
    ends = np.cumsum([len(p.vertices) for p in parts])
    for pos in sample:
        a, b = aligned[order[pos : pos + 2]]
        i, j = np.searchsorted(ends, [a[0], b[0]], side="right")
        left, right = parts[i], parts[j]
        u, v = (
            a - (int(ends[i]) - len(left.vertices)),
            b - (int(ends[j]) - len(right.vertices)),
        )
        kinds = []
        if i != j:
            kinds.append("primitive_split")
        if left.material != right.material:
            kinds.append("material_split")
        if left.node != right.node:
            kinds.append("node_split")
        names = left.attrs.keys() & right.attrs.keys()
        for name in names:
            if name != "NORMAL" and not name.startswith("TEXCOORD_"):
                continue
            x, y = left.attrs[name], right.attrs[name]
            if x.dtype == y.dtype and not np.array_equal(x[u], y[v]):
                kinds.append("normal_split" if name == "NORMAL" else "uv_split")
        for kind in set(kinds or ["unclassified"]):
            evidence[kind] += 1
        if len(evidence["examples"]) < 8:
            evidence["examples"].append(
                dict(
                    indexed_edges=[a.tolist(), b.tolist()],
                    evidence=sorted(set(kinds)),
                    nodes=[left.node, right.node],
                    primitives=[left.primitive, right.primitive],
                )
            )
    return evidence


def _manifold(asset):
    """Check explicit EXT_mesh_manifold mappings independently of global grouping."""
    reports = []
    try:
        for mesh_id in sorted({p.mesh for p in asset.parts}):
            mesh = asset.header["meshes"][mesh_id]
            ext = mesh.get("extensions", {}).get("EXT_mesh_manifold")
            if ext is None:
                continue
            prims = mesh["primitives"]
            target = ext["manifoldPrimitive"]
            attrs = {}
            views = set()
            for p in prims:
                for name, idx in p["attributes"].items():
                    if attrs.setdefault(name, idx) != idx:
                        raise ValueError("Inconsistent manifold attributes")
                views.add(asset.header["accessors"][p["indices"]]["bufferView"])
            if (
                len(views) != 1
                or target["attributes"] != {"POSITION": attrs["POSITION"]}
                or "material" in target
                or "targets" in target
                or target.get("mode", 4) != 4
            ):
                raise ValueError("Invalid manifold primitive")
            v = asset.accessor(attrs["POSITION"]).astype(float)
            f = np.concatenate(
                [
                    asset.accessor(p["indices"], indices=True).astype(np.int32)
                    for p in prims
                ]
            )
            actual = asset.accessor(target["indices"], indices=True, sparse=True)
            edits = 0
            if "mergeIndices" in ext or "mergeValues" in ext:
                ids = asset.accessor(ext["mergeIndices"], indices=True)
                vals = asset.accessor(ext["mergeValues"], indices=True)
                if (
                    len(ids) != len(vals)
                    or np.any(ids[1:] <= ids[:-1])
                    or vals.max() >= len(v)
                    or ids.max() >= len(f)
                    or not np.array_equal(v[f[ids]], v[vals])
                ):
                    raise ValueError("Invalid manifold merge mapping")
                edits = len(ids)
                f[ids] = vals
            if not np.array_equal(actual, f):
                raise ValueError("Manifold indices differ from declared merge")
            stats, _, _, _ = _metrics(v, f.reshape(-1, 3))
            if any(
                stats[k]
                for k in (
                    "boundary",
                    "nonmanifold",
                    "winding",
                    "degenerate",
                    "duplicates",
                )
            ):
                raise ValueError("Manifold primitive fails topology checks")
            reports.append(dict(mesh=mesh_id, merged_corners=edits, metrics=stats))
    except (IndexError, KeyError, TypeError, AttributeError) as exc:
        raise ValueError("Invalid EXT_mesh_manifold mapping") from exc
    return reports


def indexed_scene(asset):
    """Keep each instance distinct, in world space and scene traversal order."""
    parts = asset.parts
    v = np.concatenate([p.vertices for p in parts])
    offsets = np.cumsum([0] + [len(p.vertices) for p in parts[:-1]])
    f = np.concatenate([p.faces + int(start) for p, start in zip(parts, offsets)])
    return v, f


def vertex_changes(before, after):
    """Compare full, unique defect IDs in a verified common ID space.

    The simulation uses XYZ groups on both sides. The reopened copy uses
    unchanged source IDs or unchanged XYZ groups, never an approximate match.
    """
    if before is None or after is None:
        return dict(
            verification_coverage="incomplete",
            unmatched_regions=None,
            resolved_defects=None,
            persistent_defects=None,
            introduced_defects=None,
            examples=None,
        ), None
    groups = {
        "resolved": np.setdiff1d(before, after, assume_unique=True),
        "persistent": np.intersect1d(before, after, assume_unique=True),
        "introduced": np.setdiff1d(after, before, assume_unique=True),
    }
    return dict(
        verification_coverage="complete",
        unmatched_regions=0,
        resolved_defects=len(groups["resolved"]),
        persistent_defects=len(groups["persistent"]),
        introduced_defects=len(groups["introduced"]),
        examples={key: _sample(ids, 24).tolist() for key, ids in groups.items()},
    ), groups


def audit(asset, *, defect_ids=None, seam_context=None):
    parts = asset.parts
    v, f = indexed_scene(asset)
    # Affine transforms preserve collinearity, but world-space roundoff
    # can turn a zero cross product into a tiny nonzero one. Both views
    # retain the original face order, so they can share this local mask.
    local_bad = None
    identity = np.eye(4)
    if any(not np.array_equal(p.transform, identity) for p in parts):
        local_bad = np.concatenate(
            [_degenerate(p.attrs["POSITION"], p.faces) for p in parts]
        )
    indexed, boundary, multi, raw_ids = _metrics(v, f, local_bad, links=True)
    unique, inv = np.unique(v, axis=0, return_inverse=True)
    inv = inv.ravel().astype(np.int32)
    positions, remaining, hazard, grouped_ids = _metrics(
        unique, inv[f], local_bad, links=True
    )
    del remaining
    if seam_context is not None:
        seam_context.update(boundary=boundary, groups=inv)
    seams = _seams(parts, boundary, inv)
    attrs = dict(
        primitives=len(parts),
        nodes=len({p.node for p in parts}),
        materials=len(asset.header.get("materials", [])),
        textures=len(asset.header.get("textures", [])),
        images=len(asset.header.get("images", [])),
        image_mime_mismatches=len(asset.image_mismatches),
        image_mime_examples=asset.image_mismatches[:8],
        uv_sets=sorted(
            {a for p in parts for a in p.attrs if a.startswith("TEXCOORD_")}
        ),
        normal_primitives=sum("NORMAL" in p.attrs for p in parts),
    )
    risks = [
        key
        for key in ("duplicates", "degenerate", "nonmanifold", "winding")
        if indexed[key]
    ]
    if len(boundary):
        risks.append("open_boundary")
    if len(v) > len(unique):
        risks.append("coincident_positions")
    if len(boundary) > positions["boundary"]:
        risks.append("boundary_reduction")
    for k in ("nonmanifold", "duplicates", "winding"):
        if positions[k] > indexed[k]:
            risks.append("grouped_" + k)
    if any(np.linalg.det(p.transform[:3, :3]) < 0 for p in parts):
        risks.append("mirrored_node")
    if defect_ids is not None:
        # Keep full IDs in memory for copy verification only. Never compare
        # the bounded examples or serialize a mesh-sized list in a report.
        defect_ids.update(indexed=raw_ids, positions=grouped_ids)
    original_sites = None if raw_ids is None else np.unique(inv[raw_ids])
    grouping, groups = vertex_changes(original_sites, grouped_ids)
    isolated = None
    if groups is not None:
        # Exclude endpoints of overfull edges to isolate disconnected fans.
        isolated = len(np.setdiff1d(groups["introduced"], hazard.ravel()))
    for name, ids in (("indexed", raw_ids), ("positions", grouped_ids)):
        if ids is None:
            risks.append(name + "_vertex_links_incomplete")
        elif len(ids):
            risks.append(name + "_nonmanifold_vertices")

    def examples(ids, coords):
        if ids is None:
            return None
        return [
            dict(id=int(idx), xyz=coords[idx].tolist()) for idx in _sample(ids, 24)
        ]

    result = dict(
        vertex_changes=dict(grouping=grouping, copy=None),
        introduced_nonmanifold_vertices=grouping["introduced_defects"],
        introduced_without_overfull_edge=isolated,
        indexed=indexed,
        positions=positions,
        risks=risks,
        attributes=attrs,
        seams=seams,
        manifold_mappings=_manifold(asset),
        regions={
            "indexed_nonmanifold_vertices": examples(raw_ids, v),
            "positions_nonmanifold_vertices": examples(grouped_ids, unique),
            "indexed_boundary": _sample(boundary, 24).tolist(),
            "indexed_nonmanifold": _sample(multi, 24).tolist(),
            "grouped_nonmanifold_xyz": unique[_sample(hazard, 24)].tolist(),
        },
    )
    # Keep reports independent of mesh size. No source textures are copied.
    outline = v[_sample(f, 1600)]
    preview = {
        "context": outline,
        "indexed_vertices": v[_sample(raw_ids, 360)] if raw_ids is not None else v[:0],
        "positions_vertices": unique[_sample(grouped_ids, 360)]
        if grouped_ids is not None else unique[:0],
        "boundary": v[_sample(boundary, 360)],
        "hazard": unique[_sample(hazard, 360)],
        "indexed": v[_sample(multi, 360)],
    }
    if groups is not None:
        for key, ids in groups.items():
            preview[key] = unique[_sample(ids, 360)]
    return result, preview
