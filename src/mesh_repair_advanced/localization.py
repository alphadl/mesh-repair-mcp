"""Deterministic geometry regions and strict selectors for repair tools.

Indices refer to this exact triangle snapshot, never to a Blender polygon list.
Component IDs use raw vertex connectivity and are ordered by first face index.
"""

from __future__ import annotations
from collections import defaultdict
import hashlib
import numpy as np
from .models import MeshData
from .backends.numpy_backend import _valid_faces, _topology


def _validated(mesh):
    if not isinstance(mesh, MeshData):
        raise TypeError("mesh must be MeshData")
    return MeshData(mesh.vertices, mesh.faces, mesh.metadata)


def _coordinate_space(mesh):
    source = mesh.metadata.get("blender_source")
    return mesh.metadata.get(
        "coordinate_space",
        source.get("coordinate_space", "input_coordinates")
        if isinstance(source, dict)
        else "input_coordinates",
    )


def component_regions(mesh):
    """Return full, ordered raw vertex-connected component index sets.

    Unused vertices form single-vertex components after components with faces.
    This helper has no output truncation and is intended for geometry operations.
    """
    mesh = _validated(mesh)
    parent = list(range(len(mesh.vertices)))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for face in mesh.faces:
        a, b, c = map(int, face)
        for u, v in ((a, b), (b, c)):
            ru, rv = root(u), root(v)
            if ru != rv:
                parent[rv] = ru
    vertices = defaultdict(list)
    faces = defaultdict(list)
    for i in range(len(parent)):
        vertices[root(i)].append(i)
    for i, face in enumerate(mesh.faces):
        faces[root(int(face[0]))].append(i)
    groups = [
        {"vertex_indices": values, "face_indices": faces[key]}
        for key, values in vertices.items()
    ]
    groups.sort(
        key=lambda x: (
            x["face_indices"][0] if x["face_indices"] else len(mesh.faces),
            x["vertex_indices"][0],
        )
    )
    return groups


def _indices(value, count, name):
    if not isinstance(value, list) or not value:
        raise ValueError(f"{name} must be a non-empty list of integer indices")
    if any(type(i) is not int or i < 0 or i >= count for i in value):
        raise ValueError(f"{name} contains an out-of-range or non-integer index")
    return np.asarray(sorted(set(value)), dtype=np.int64)


def _bounds(value):
    if not isinstance(value, dict) or set(value) != {"min", "max"}:
        raise ValueError("bounds must contain exactly min and max")
    lower, upper = np.asarray(value["min"]), np.asarray(value["max"])
    if (
        lower.shape != (3,)
        or upper.shape != (3,)
        or not np.issubdtype(lower.dtype, np.number)
        or not np.issubdtype(upper.dtype, np.number)
    ):
        raise ValueError("bounds min/max must each contain 3 real numbers")
    if (
        np.iscomplexobj(lower)
        or np.iscomplexobj(upper)
        or not np.isfinite(lower).all()
        or not np.isfinite(upper).all()
        or np.any(lower > upper)
    ):
        raise ValueError("bounds must be finite and min must not exceed max")
    return lower.astype(float), upper.astype(float)


def resolve_region(mesh, selection):
    """Resolve vertices/faces/bounds/component selector with optional 0..10 rings.

    Exactly one selector key is required. Explicit face selection retains those
    face IDs at rings=0. Vertex/bounds selectors return all incident triangles.
    ``affected_face_indices`` always includes triangles incident to movable
    vertices, which can be larger than an explicit face selection.
    """
    mesh = _validated(mesh)
    if not isinstance(selection, dict):
        raise ValueError("selection must be an object")
    selectors = {"vertex_indices", "face_indices", "bounds", "component"}
    keys = set(selection) & selectors
    if len(keys) != 1 or set(selection) - selectors - {"rings", "fingerprint"}:
        raise ValueError(
            "selection requires exactly one of vertex_indices, face_indices, bounds, component and optional rings"
        )
    if "fingerprint" in selection and selection["fingerprint"] != mesh.fingerprint():
        raise ValueError(
            "selection fingerprint does not match this mesh snapshot; localize defects again"
        )
    rings = selection.get("rings", 0)
    if type(rings) is not int or not 0 <= rings <= 10:
        raise ValueError("rings must be an integer in [0,10]")
    name = next(iter(keys))
    explicit_faces = None
    if name == "vertex_indices":
        vertices = _indices(selection[name], len(mesh.vertices), name)
    elif name == "face_indices":
        explicit_faces = _indices(selection[name], len(mesh.faces), name)
        vertices = np.unique(mesh.faces[explicit_faces])
    elif name == "bounds":
        lower, upper = _bounds(selection[name])
        vertices = np.flatnonzero(
            np.all((mesh.vertices >= lower) & (mesh.vertices <= upper), axis=1)
        )
        if not len(vertices):
            raise ValueError("bounds contain no vertices; no repair region selected")
    else:
        component = selection[name]
        groups = component_regions(mesh)
        if type(component) is not int or not 0 <= component < len(groups):
            raise ValueError(f"component must be an integer in [0,{len(groups) - 1}]")
        vertices = np.asarray(groups[component]["vertex_indices"], dtype=np.int64)
        explicit_faces = np.asarray(groups[component]["face_indices"], dtype=np.int64)
    mask = np.zeros(len(mesh.vertices), dtype=bool)
    mask[vertices] = True
    for _ in range(rings):
        incident = np.any(mask[mesh.faces], axis=1)
        mask[mesh.faces[incident].ravel()] = True
    vertices = np.flatnonzero(mask)
    affected = np.flatnonzero(np.any(mask[mesh.faces], axis=1))
    faces = explicit_faces if explicit_faces is not None and rings == 0 else affected
    points = mesh.vertices[vertices]
    return {
        "fingerprint": mesh.fingerprint(),
        "vertex_indices": vertices.tolist(),
        "face_indices": faces.tolist(),
        "affected_face_indices": affected.tolist(),
        "bounds": {
            "min": points.min(axis=0).tolist(),
            "max": points.max(axis=0).tolist(),
        },
        "rings": rings,
        "coordinate_space": _coordinate_space(mesh),
    }


def _vertex_link_bad(links):
    result = []
    for vertex, pairs in links.items():
        adjacency = defaultdict(list)
        for a, b in pairs:
            adjacency[a].append(b)
            adjacency[b].append(a)
        bad = any(len(v) > 2 for v in adjacency.values()) or sum(
            len(v) == 1 for v in adjacency.values()
        ) not in (0, 2)
        seen = set()
        stack = [next(iter(adjacency))]
        while stack:
            cur = stack.pop()
            if cur not in seen:
                seen.add(cur)
                stack.extend(adjacency[cur])
        if bad or len(seen) != len(adjacency):
            result.append(int(vertex))
    return sorted(result)


def _edge_groups(edges):
    adjacency = defaultdict(set)
    for a, b in edges:
        adjacency[a].add(b)
        adjacency[b].add(a)
    seen = set()
    groups = []
    for start in sorted(adjacency):
        if start in seen:
            continue
        stack = [start]
        vertices = []
        while stack:
            cur = stack.pop()
            if cur in seen:
                continue
            seen.add(cur)
            vertices.append(cur)
            stack.extend(sorted(adjacency[cur], reverse=True))
        group_edges = sorted((a, b) for a in vertices for b in adjacency[a] if a < b)
        groups.append(
            (
                sorted(vertices),
                group_edges,
                all(len(adjacency[v]) == 2 for v in vertices),
            )
        )
    return groups


def _face_regions(faces, indices, pairs=None):
    """Cluster defect faces by shared vertices and optional intersecting pairs."""
    ids = sorted(set(map(int, indices)))
    if not ids:
        return []
    parent = {i: i for i in ids}

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    vertex_face = {}
    for face in ids:
        for vertex in faces[face]:
            old = vertex_face.setdefault(int(vertex), face)
            ra, rb = root(face), root(old)
            if ra != rb:
                parent[rb] = ra
    for a, b in pairs or []:
        ra, rb = root(a), root(b)
        if ra != rb:
            parent[rb] = ra
    groups = defaultdict(list)
    for face in ids:
        groups[root(face)].append(face)
    return sorted(groups.values(), key=lambda x: x[0])


def locate_defects(mesh, backend="auto", limit=200):
    """Return bounded, index-addressable defect regions without changing geometry.

    limit bounds each index array; at most min(limit,32) regions are returned.
    NumPy reuses its bounded triangle witnesses, including shared-index pairs.
    Blender BVH localization requires bpy and checks only non-adjacent triangles.
    """
    mesh = _validated(mesh)
    if type(limit) is not int or not 1 <= limit <= 2000:
        raise ValueError("limit must be an integer in [1,2000]")
    if backend not in ("auto", "numpy", "blender", "native"):
        raise ValueError("unknown backend")
    from .backends import get_backend

    chosen = get_backend(backend)
    diagnostics = chosen.inspect(mesh)
    valid = _valid_faces(mesh)
    valid_ids = np.flatnonzero(valid)
    edges, links, _, _, _ = _topology(mesh.faces[valid])
    boundary = sorted(edge for edge, incident in edges.items() if len(incident) == 1)
    bad_edges = sorted(edge for edge, incident in edges.items() if len(incident) > 2)
    bad_vertices = _vertex_link_bad(links)
    duplicate_ids = []
    seen = set()
    for i, face in enumerate(mesh.faces):
        key = tuple(sorted(map(int, face)))
        if key in seen:
            duplicate_ids.append(i)
        seen.add(key)
    degenerate_ids = np.flatnonzero(~valid).tolist()
    fingerprint = mesh.fingerprint()
    regions = []
    region_count = 0
    max_regions = min(limit, 32)
    incident_faces = defaultdict(list)
    for index, face in enumerate(mesh.faces):
        for vertex in set(map(int, face)):
            incident_faces[vertex].append(index)

    def region(kind, vertices, faces=(), **details):
        nonlocal region_count
        vertices = sorted(set(map(int, vertices)))
        faces = sorted(set(map(int, faces)))
        if not vertices:
            return
        region_count += 1
        if len(regions) >= max_regions:
            return
        if not faces:
            faces = sorted(
                {face for vertex in vertices for face in incident_faces[vertex]}
            )
        points = mesh.vertices[vertices]
        identity = hashlib.sha256(
            (fingerprint + kind + repr(vertices) + repr(faces)).encode()
        ).hexdigest()[:16]
        truncated = len(vertices) > limit or len(faces) > limit
        record = {
            "id": kind + "_" + identity,
            "kind": kind,
            "fingerprint": fingerprint,
            "vertex_indices": vertices[:limit],
            "face_indices": faces[:limit],
            "vertex_count": len(vertices),
            "face_count": len(faces),
            "truncated": truncated,
            "coordinates": points[:limit].tolist(),
            "bounds": {
                "min": points.min(axis=0).tolist(),
                "max": points.max(axis=0).tolist(),
            },
            **details,
        }
        record["selection"] = (
            {"bounds": record["bounds"]} if truncated else {"vertex_indices": vertices}
        ) | {"fingerprint": fingerprint}
        regions.append(record)

    for vertices, boundary_edges, closed in _edge_groups(boundary):
        ids = sorted(
            {int(valid_ids[face]) for edge in boundary_edges for face, _ in edges[edge]}
        )
        region(
            "boundary_loop" if closed else "boundary_chain",
            vertices,
            ids,
            closed_loop=closed,
            edges=[list(e) for e in boundary_edges[:limit]],
            edge_count=len(boundary_edges),
        )
    for vertices, group_edges, _ in _edge_groups(bad_edges):
        ids = sorted(
            {int(valid_ids[face]) for edge in group_edges for face, _ in edges[edge]}
        )
        region(
            "non_manifold_edges",
            vertices,
            ids,
            edges=[list(e) for e in group_edges[:limit]],
            edge_count=len(group_edges),
        )
    if bad_vertices:
        region("non_manifold_vertices", bad_vertices)
    _, inverse, counts = np.unique(
        mesh.vertices, axis=0, return_inverse=True, return_counts=True
    )
    duplicate_groups = defaultdict(list)
    for index in np.flatnonzero(counts[inverse] > 1):
        duplicate_groups[int(inverse[index])].append(int(index))
    for vertices in duplicate_groups.values():
        region("duplicate_vertices", vertices)
    for kind, ids in [
        ("degenerate_faces", degenerate_ids),
        ("duplicate_faces", duplicate_ids),
    ]:
        for group in _face_regions(mesh.faces, ids):
            region(kind, np.unique(mesh.faces[group]), group)
    self_info = {
        "available": False,
        "detected": None,
        "method": "unavailable",
        "verified": False,
        "candidate_pairs": [],
        "candidate_count": None,
        "truncated": False,
        "limitations": [
            "Triangle intersection localization is unavailable on the selected backend."
        ],
    }
    if chosen.name == "numpy" and "self_intersection_details" in diagnostics:
        details = diagnostics["self_intersection_details"]
        pairs = [pair["faces"] for pair in details["pairs"]]
        self_info = {
            "available": True,
            "detected": diagnostics["self_intersection"],
            "method": diagnostics["self_intersection_check"],
            "verified": diagnostics["self_intersection_verified"],
            "candidate_pairs": pairs[:limit],
            "candidate_count": details["candidate_count"],
            "truncated": details["truncated"] or len(pairs) > limit,
            "coverage": details["coverage"],
            "limitations": diagnostics["limitations"],
        }
        for group in _face_regions(mesh.faces, [i for p in pairs for i in p], pairs):
            region("self_intersection_candidates", np.unique(mesh.faces[group]), group)
    if chosen.name == "blender":
        if len(mesh.faces) > 250000:
            self_info["limitations"] = [
                "BVH localization budget is 250000 triangles; use component or regional snapshots."
            ]
        else:
            from .backends.blender import _intersection_pairs

            pairs = _intersection_pairs(mesh.vertices, mesh.faces)
            self_info = {
                "available": True,
                "detected": bool(pairs),
                "method": "blender_bvh_non_adjacent_triangles",
                "candidate_pairs": [list(p) for p in pairs[:limit]],
                "candidate_count": len(pairs),
                "truncated": len(pairs) > limit,
                "verified": False,
                "limitations": [
                    "Floating-point BVH candidates exclude shared-vertex pairs and do not certify non-intersection."
                ],
            }
            for group in _face_regions(
                mesh.faces, [i for p in pairs for i in p], pairs
            ):
                region(
                    "self_intersection_candidates", np.unique(mesh.faces[group]), group
                )
    components = component_regions(mesh)
    component_summaries = []
    for index, group in enumerate(components[:limit]):
        points = mesh.vertices[group["vertex_indices"]]
        component_summaries.append(
            {
                "component": index,
                "vertex_count": len(group["vertex_indices"]),
                "face_count": len(group["face_indices"]),
                "vertex_indices": group["vertex_indices"][:limit],
                "face_indices": group["face_indices"][:limit],
                "truncated": len(group["vertex_indices"]) > limit
                or len(group["face_indices"]) > limit,
                "bounds": {
                    "min": points.min(axis=0).tolist(),
                    "max": points.max(axis=0).tolist(),
                },
                "selection": {"component": index, "fingerprint": fingerprint},
            }
        )
    return {
        "schema_version": "1.0",
        "fingerprint": fingerprint,
        "backend": chosen.name,
        "coordinate_space": _coordinate_space(mesh),
        "diagnostics": diagnostics,
        "regions": regions,
        "region_count": region_count,
        "regions_truncated": region_count > max_regions,
        "components": component_summaries,
        "component_count": len(components),
        "components_truncated": len(components) > limit,
        "component_numbering": "raw vertex connectivity, ordered by smallest face index; unused vertices last",
        "self_intersections": self_info,
        "limits": {"max_indices_per_region": limit, "max_regions": max_regions},
        "limitations": [
            "Indices refer to this exact triangle snapshot; topology edits invalidate them.",
            "A truncated region selection uses its AABB and may include neighboring geometry.",
        ],
    }
