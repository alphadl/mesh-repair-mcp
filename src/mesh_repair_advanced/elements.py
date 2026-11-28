"""Bounded, version-addressed mesh element inventories for explicit editing."""

from __future__ import annotations
import numpy as np
from .localization import resolve_region


def describe_elements(mesh, kind="edges", *, region=None, offset=0, limit=100):
    if kind not in ("vertices", "edges", "faces", "boundary_loops"):
        raise ValueError("unknown element kind")
    if type(offset) is not int or offset < 0:
        raise ValueError("offset must be a non-negative integer")
    if type(limit) is not int or not 1 <= limit <= 1000:
        raise ValueError("limit must be in [1,1000]")
    selected = (
        None if region is None else set(resolve_region(mesh, region)["vertex_indices"])
    )
    faces = mesh.faces
    vertices = mesh.vertices
    raw = np.sort(
        np.concatenate([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]]), axis=1
    )
    edges, counts = np.unique(raw, axis=0, return_counts=True)
    warnings = []
    if kind == "vertices":
        ids = list(range(len(vertices))) if selected is None else sorted(selected)
        values = [
            {"index": int(i), "position": vertices[i].tolist()}
            for i in ids[offset : offset + limit]
        ]
    elif kind == "faces":
        ids = [
            i
            for i, f in enumerate(faces)
            if selected is None or all(int(v) in selected for v in f)
        ]
        values = [
            {
                "index": i,
                "vertex_indices": faces[i].tolist(),
                "center": vertices[faces[i]].mean(axis=0).tolist(),
            }
            for i in ids[offset : offset + limit]
        ]
    elif kind == "edges":
        ids = [
            i
            for i, e in enumerate(edges)
            if selected is None or all(int(v) in selected for v in e)
        ]
        values = [
            {
                "index": i,
                "vertex_indices": edges[i].tolist(),
                "incident_faces": int(counts[i]),
                "length": float(
                    np.linalg.norm(vertices[edges[i, 0]] - vertices[edges[i, 1]])
                ),
            }
            for i in ids[offset : offset + limit]
        ]
    else:
        pending = {tuple(map(int, e)) for e, n in zip(edges, counts) if n == 1}
        neighbors = {}
        for a, b in pending:
            neighbors.setdefault(a, set()).add(b)
            neighbors.setdefault(b, set()).add(a)
        loops = []
        while pending:
            edge = min(pending)
            component = {edge}
            stack = [edge]
            points = set(edge)
            while stack:
                a, b = stack.pop()
                for v in (a, b):
                    for other in neighbors[v]:
                        pair = tuple(sorted((v, other)))
                        if pair in pending and pair not in component:
                            component.add(pair)
                            points.update(pair)
                            stack.append(pair)
            pending.difference_update(component)
            if any(len(neighbors[v]) != 2 for v in points):
                warnings.append(
                    "An open or branching boundary cannot be represented as a closed loop"
                )
                continue
            start = min(points)
            ordered = [start]
            previous = None
            current = start
            while True:
                choices = sorted(
                    neighbors[current] - ({previous} if previous is not None else set())
                )
                nxt = choices[0]
                if nxt == start:
                    break
                if nxt in ordered:
                    raise ValueError("invalid boundary traversal")
                ordered.append(nxt)
                previous, current = current, nxt
            if selected is None or all(v in selected for v in ordered):
                loops.append(ordered)
        loops.sort(key=lambda x: tuple(x))
        ids = list(range(len(loops)))
        directed = {(int(f[j]), int(f[(j + 1) % 3])) for f in faces for j in range(3)}
        values = []
        remaining_indices = 10000
        for i in ids[offset : offset + limit]:
            if remaining_indices <= 0:
                break
            loop = loops[i]
            size = min(len(loop), 4096, remaining_indices)
            same = [(a, b) in directed for a, b in zip(loop, loop[1:] + loop[:1])]
            winding = (
                "same" if all(same) else "opposite" if not any(same) else "inconsistent"
            )
            values.append(
                {
                    "index": i,
                    "vertex_indices": loop[:size],
                    "closed": True,
                    "vertex_count": len(loop),
                    "complete": size == len(loop),
                    "incident_winding": winding,
                }
            )
            remaining_indices -= size
            if size < len(loop):
                warnings.append(
                    "Boundary vertex list truncated; incomplete loops cannot be passed to surgery operators"
                )
    total = len(ids)
    end = offset + len(values)
    return {
        "kind": kind,
        "fingerprint": mesh.fingerprint(),
        "elements": values,
        "total": total,
        "offset": offset,
        "next_offset": end if end < total else None,
        "warnings": sorted(set(warnings)),
        "index_convention": "Current triangle snapshot; edges sorted lexicographically by their unordered vertex pairs.",
        "region_selection": "Only elements fully inside the selected vertex set are included.",
    }
