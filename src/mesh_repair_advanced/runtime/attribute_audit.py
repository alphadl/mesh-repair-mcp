"""Read the authored mesh's UV continuity and attribute inventory inside Blender."""

import math

import numpy as np


def _integers(collection, attribute, width=1):
    result = np.empty(len(collection) * width, dtype=np.int32)
    collection.foreach_get(attribute, result)
    return result if width == 1 else result.reshape(-1, width)


def _inventory(collection, describe):
    return {
        "count": len(collection),
        "items": [
            describe(collection[index]) for index in range(min(len(collection), 256))
        ],
        "truncated": len(collection) > 256,
    }


def _chart_ids(face_count, left, right):
    parent = list(range(face_count))

    def root(index):
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    for first, second in zip(left, right):
        a, b = root(int(first)), root(int(second))
        if a != b:
            parent[b] = a
    return np.fromiter(
        (root(face) for face in range(face_count)), np.int64, count=face_count
    )


def _uv_charts(data, uv_tolerance):
    starts = _integers(data.polygons, "loop_start")
    counts = _integers(data.polygons, "loop_total")
    corners = len(data.loops)
    following = np.arange(1, corners + 1)
    following[starts + counts - 1] = starts
    polygon = np.repeat(np.arange(len(starts)), counts)
    vertex = _integers(data.loops, "vertex_index")
    edge = _integers(data.loops, "edge_index")
    order = edge.argsort(kind="stable")
    uses = np.bincount(edge, minlength=len(data.edges))
    pairs = order[uses[edge[order]] == 2].reshape(-1, 2)
    left, right = pairs.T
    same_order = vertex[left] == vertex[right]
    right_first = np.where(same_order, right, following[right])
    right_last = np.where(same_order, following[right], right)
    for layer in data.uv_layers:
        coords = np.empty(corners * 2, dtype=np.float32)
        layer.data.foreach_get("uv", coords)
        uv = coords.reshape(-1, 2).astype(np.float64)
        finite = np.isfinite(uv).all(axis=1)
        with np.errstate(invalid="ignore"):
            matches = (np.abs(uv[left] - uv[right_first]) <= uv_tolerance).all(
                axis=1
            ) & (np.abs(uv[following[left]] - uv[right_last]) <= uv_tolerance).all(
                axis=1
            )
        valid_pairs = (
            finite[left]
            & finite[following[left]]
            & finite[right_first]
            & finite[right_last]
        )
        active = matches & valid_pairs
        ids = _chart_ids(len(starts), polygon[left[active]], polygon[right[active]])
        yield (
            layer.name,
            uv,
            ids,
            int((valid_pairs & ~matches).sum()),
            int((~valid_pairs).sum()),
        )


def source_chart_ids(data, tolerance=1e-6):
    """Map each source polygon to its connected UV chart for each UV set."""
    return {name: ids for name, _, ids, _, _ in _uv_charts(data, tolerance)}


def audit_attributes(obj, *, uv_tolerance=1e-6, max_charts=32):
    """Count UV charts by continuity at both endpoints of each manifold mesh edge."""
    if obj.type != "MESH":
        raise ValueError("Choose a mesh object")
    if (
        type(uv_tolerance) not in (int, float)
        or not math.isfinite(uv_tolerance)
        or not 0 <= uv_tolerance <= 0.01
    ):
        raise ValueError("uv_tolerance must be finite and between 0 and 0.01 UV units")
    if type(max_charts) is not int or not 1 <= max_charts <= 256:
        raise ValueError("max_charts must be an integer between 1 and 256")
    if obj.mode == "EDIT":
        raise ValueError("Switch to Object Mode to audit the authored mesh")
    data = obj.data
    if len(data.loops) > 1_000_000:
        raise ValueError(
            "UV audit is limited to one million polygon corners per object"
        )
    data.calc_loop_triangles()
    triangles = _integers(data.loop_triangles, "loops", 3)
    uses = np.bincount(_integers(data.loops, "edge_index"), minlength=len(data.edges))
    reports = []
    for layer, uv, ids, discontinuous, indeterminate in _uv_charts(data, uv_tolerance):
        finite = np.isfinite(uv).all(axis=1)
        sizes = np.unique(ids, return_counts=True)[1]
        valid_triangles = finite[triangles].all(axis=1)
        a, b, c = uv[triangles[valid_triangles]].transpose(1, 0, 2)
        u, v = b - a, c - a
        area2 = u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]
        epsilon = uv_tolerance**2
        reports.append(
            {
                "name": layer,
                "charts": {
                    "count": len(sizes),
                    "largest_face_counts": sorted(map(int, sizes), reverse=True)[
                        :max_charts
                    ],
                },
                "discontinuous_manifold_edges": discontinuous,
                "indeterminate_manifold_edges": indeterminate,
                "nonfinite_corners": int((~finite).sum()),
                "degenerate_triangles": int((np.abs(area2) <= epsilon).sum()),
                "clockwise_triangles": int((area2 < -epsilon).sum()),
                "counterclockwise_triangles": int((area2 > epsilon).sum()),
                "nonfinite_triangles": int((~valid_triangles).sum()),
            }
        )

    def channel(item):
        return {"name": item.name, "type": item.data_type, "domain": item.domain}

    keys = data.shape_keys.key_blocks if data.shape_keys else ()
    return {
        "object_name": obj.name,
        "mesh_name": data.name,
        "geometry": "base_mesh",
        "polygons": len(data.polygons),
        "corners": len(data.loops),
        "triangles": len(triangles),
        "boundary_edges": int((uses == 1).sum()),
        "non_manifold_edges": int((uses > 2).sum()),
        "marked_seam_edges": sum(bool(e.use_seam) for e in data.edges),
        "uv_tolerance": uv_tolerance,
        "uv_layers": reports,
        "materials": _inventory(
            obj.material_slots,
            lambda slot: slot.material.name if slot.material else None,
        ),
        "attributes": _inventory(data.attributes, channel),
        "color_attributes": _inventory(data.color_attributes, channel),
        "shape_keys": _inventory(keys, lambda item: item.name),
        "vertex_groups": _inventory(obj.vertex_groups, lambda item: item.name),
    }
