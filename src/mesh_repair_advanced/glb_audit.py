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


def _metrics(vertices, faces, local_bad=None):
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
    edges.sort()
    del i, j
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
    return stats, boundary, multi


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
            stats, _, _ = _metrics(v, f.reshape(-1, 3))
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


def audit(asset):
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
    indexed, boundary, multi = _metrics(v, f, local_bad)
    unique, inv = np.unique(v, axis=0, return_inverse=True)
    inv = inv.ravel().astype(np.int32)
    positions, remaining, hazard = _metrics(unique, inv[f], local_bad)
    del remaining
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
    result = dict(
        indexed=indexed,
        positions=positions,
        risks=risks,
        attributes=attrs,
        seams=seams,
        manifold_mappings=_manifold(asset),
        regions={
            "indexed_boundary": _sample(boundary, 24).tolist(),
            "indexed_nonmanifold": _sample(multi, 24).tolist(),
            "grouped_nonmanifold_xyz": unique[_sample(hazard, 24)].tolist(),
        },
    )
    # Keep reports independent of mesh size. No source textures are copied.
    outline = v[_sample(f, 1600)]
    preview = {
        "context": outline,
        "boundary": v[_sample(boundary, 360)],
        "hazard": unique[_sample(hazard, 360)],
        "indexed": v[_sample(multi, 360)],
    }
    return result, preview
