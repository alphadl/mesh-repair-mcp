"""Bounded batches of float64 triangle pairs for independent verification.

The index uses Morton codes for locality only. Quantization never participates
in a contact decision. Every unproven separation goes to the scalar clipper.
"""
from __future__ import annotations

import numpy as np

# Keep the live traversal frontier and the narrow-phase scratch buffers bounded
# even when every triangle has the same bounding box.
_BATCH = 16384
_EPS = 128.0 * np.finfo(np.float64).eps


def _order(low, high):
    center = (low + high) * 0.5
    center -= center.min(axis=0)
    span = center.max(axis=0)
    center /= np.where(span > 0, span, 1.0)
    codes = np.zeros(len(center), dtype=np.uint64)
    # Spread 21 bits of each coordinate into every third bit of a uint64.
    for axis in range(3):
        v = (center[:, axis] * 2097151).astype(np.uint64)
        for shift, mask in (
            (32, 0x1F00000000FFFF),
            (16, 0x1F0000FF0000FF),
            (8, 0x100F00F00F00F00F),
            (4, 0x10C30C30C30C30C3),
            (2, 0x1249249249249249),
        ):
            v = (v | (v << shift)) & mask
        codes |= v << axis
    return np.argsort(codes, kind="stable")


def _levels(low, high, order):
    """Each parent encloses both child boxes, or one at an odd right edge."""
    boxes = [(low[order], high[order])]
    while len(boxes[-1][0]) > 1:
        low, high = boxes[-1]
        left, right = low[::2].copy(), high[::2].copy()
        n = len(low) // 2
        np.minimum(left[:n], low[1::2], out=left[:n])
        np.maximum(right[:n], high[1::2], out=right[:n])
        boxes.append((left, right))
    return boxes


def _overlap(first, second, i, j, tolerance):
    # Express bounds as in the scalar sweep. Retain equality at tolerance.
    low_a, high_a = first
    low_b, high_b = second
    keep = np.ones(len(i), dtype=bool)
    for axis in range(3):
        keep &= high_a[i, axis] >= low_b[j, axis] - tolerance
        keep &= high_b[j, axis] >= low_a[i, axis] - tolerance
    return keep


def _leaf_candidates(left, right, boxes, tolerance, budget, state):
    """Prune a leaf only when separated from the entire opposite subtree.

    A parent encloses both children. If the tolerance-expanded parent misses
    this leaf on any axis, both child pairs would fail the same AABB test.
    Overlap never establishes contact and never skips the leaf comparison.
    """
    n = len(boxes[0][0])

    def children(nodes, opposite):
        ids = nodes[:, None] * 2 + [0, 1]
        valid = ids < n
        # A singleton parent is already a leaf. Count that comparison in
        # the leaf budget, never as an internal pruning test.
        eligible = (nodes != opposite) & (opposite * 2 + 1 < n)
        # Bound the extra traversal even on adversarial, widely spaced
        # siblings. Once spent, keep all untested leaves for normal descent.
        remaining = 4 * budget - state["leaf_parent_tests"]
        if remaining:
            rows, cols = np.nonzero(valid & eligible[:, None])
            rows, cols = rows[:remaining], cols[:remaining]
            i, j = ids[rows, cols], opposite[rows]
            state["leaf_parent_tests"] += len(i)
            state["internal_box_tests"] += len(i)
            valid[rows, cols] = _overlap(boxes[0], boxes[1], i, j, tolerance)
        return ids, valid

    a, active_a = children(left, right)
    b, active_b = children(right, left)
    valid = active_a[:, :, None] & active_b[:, None, :]
    valid &= a[:, :, None] < b[:, None, :]
    rows, x, y = np.nonzero(valid)
    return a[rows, x], b[rows, y]


def box_pairs(low, high, tolerance, budget, state):
    """Visit unordered leaf pairs once. Internal node comparisons are separate."""
    order = _order(low, high)
    boxes = _levels(low, high, order)
    state.update(internal_box_tests=0, leaf_parent_tests=0)
    # Small searches already fit even if every pair reaches the leaves.
    prune = len(low) * (len(low) - 1) // 2 > budget

    def visit(level, left, right):
        lo = boxes[level][0]
        # Only the upper triangular half of the self-query is needed.
        if not level and prune:
            i, j = _leaf_candidates(left, right, boxes, tolerance, budget, state)
        else:
            i = np.repeat(left * 2, 4)
            j = np.repeat(right * 2, 4)
            i[2::4] += 1
            i[3::4] += 1
            j[1::2] += 1
            valid = (j < len(lo)) & ((i <= j) if level else (i < j))
            i, j = i[valid], j[valid]
        if level:
            state["internal_box_tests"] += len(i)
        else:
            remaining = budget - state["examined"]
            if len(i) > remaining:
                state["stopped"] = True
                i, j = i[:remaining], j[:remaining]
            state["examined"] += len(i)
        keep = _overlap(boxes[level], boxes[level], i, j, tolerance)
        i, j = i[keep], j[keep]
        for start in range(0, len(i), _BATCH):
            a, b = i[start : start + _BATCH], j[start : start + _BATCH]
            if level:
                yield from visit(level - 1, a, b)
                if state["stopped"]:
                    break
            else:
                x, y = order[a], order[b]
                yield np.minimum(x, y), np.maximum(x, y)

    if len(boxes) > 1:
        root = np.zeros(1, dtype=np.intp)
        yield from visit(len(boxes) - 2, root, root)


def _dot(x, y):
    return np.einsum("...i,...i->...", x, y)


def _unit(x):
    length = np.sqrt(_dot(x, x))
    # Do not amplify subnormal squared lengths into distorted directions.
    safe = length > np.sqrt(np.finfo(np.float64).tiny)
    return x / np.where(safe, length, 1.0)[..., None]


def _separate_vertex(a, b, shared_a, shared_b, margin):
    """Find a plane through the common point, separating both open cones.

    A direction strictly positive on the two rays from a and strictly
    negative on those from b proves their intersection is confined to the
    shared point. Failure to find one proves nothing.
    """
    n = len(a)
    origin = a[shared_a].reshape(n, 1, 3)
    rays = np.concatenate(
        (a[~shared_a].reshape(n, 2, 3) - origin,
         origin - b[~shared_b].reshape(n, 2, 3)), axis=1
    )
    unit = _unit(rays)
    direction = _unit(unit.sum(axis=1))
    separated = (_dot(rays, direction[:, None]) > margin[:, None]).all(axis=1)
    ids = np.flatnonzero(~separated)
    if not len(ids):
        return separated

    # On skew fans the mean ray can miss a separating direction. A closest
    # point to the origin on the hull of the four unit rays suggests a
    # direction normal to a facet, or the bisector of an edge. These are
    # only guesses: verify the projection of all four *original* rays.
    u = unit[ids]
    i, j = np.triu_indices(4, 1)
    midpoints = u[:, i] + u[:, j]
    i, j, k = (0, 0, 0, 1), (1, 1, 2, 2), (2, 3, 3, 3)
    normals = np.cross(u[:, j] - u[:, i], u[:, k] - u[:, i])
    axes = _unit(np.concatenate((midpoints, normals), axis=1))
    dots = np.einsum("nij,nkj->nik", axes, rays[ids])
    gap = np.maximum(dots.min(axis=2), -dots.max(axis=2))
    separated[ids] = (gap > margin[ids, None]).any(axis=1)
    return separated


def _separate_edge(a, b, shared_a, shared_b, margin):
    """Check that the two nonshared corners lie on opposite sides of the edge.

    Cross products rotate the projected rays by the same quarter turn.
    Opposite open half-planes rule out folded coplanar overlaps. A resolved
    nonzero distance from the other face plane also confines intersection
    to the line of the common edge.
    """
    shared = a[shared_a].reshape(len(a), 2, 3)
    origin = shared[:, 0]
    edge = _unit(shared[:, 1] - origin)
    u, v = a[~shared_a] - origin, b[~shared_b] - origin
    left, right = np.cross(edge, u), np.cross(edge, v)
    length = np.sqrt(_dot(left, left)) + np.sqrt(_dot(right, right))
    opposite = _dot(left, right) < -margin * length
    # The scalar triple product can lose precision when both rays run
    # almost parallel to the edge. Bound error with the original lengths,
    # not the much smaller lengths of the projections.
    span = np.sqrt(_dot(u, u)) + np.sqrt(_dot(v, v))
    nonplanar = np.abs(_dot(left, v)) > margin * span
    return opposite | nonplanar


def _gap(a, b, axis, margin):
    """The direction need not be exact. A resolved projection gap suffices."""
    u = _dot(a, axis[:, None])
    v = _dot(b, axis[:, None])
    return ((u.min(axis=1) - v.max(axis=1) > margin)
            | (v.min(axis=1) - u.max(axis=1) > margin))


def _separate_disjoint(a, b, margin):
    # Center both triangles together before projection. Face normals and
    # in-plane edge normals handle many coplanar tessellation neighbors.
    origin = a[:, :1]
    a, b = a - origin, b - origin
    separated = np.zeros(len(a), dtype=bool)
    for tri in (a, b):
        normal = _unit(np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]))
        separated |= _gap(a, b, normal, margin)
        for k in range(3):
            ids = np.flatnonzero(~separated)
            if not len(ids):
                return separated
            axis = _unit(np.cross(tri[ids, k] - tri[ids, k - 1], normal[ids]))
            separated[ids] |= _gap(a[ids], b[ids], axis, margin[ids])
    return separated


def unresolved(faces, triangles, i, j, tolerance):
    """Vectorized separation witnesses. Never reject on adjacency alone."""
    equal = faces[i, :, None] == faces[j, None, :]
    count = equal.sum(axis=(1, 2))
    a, b = triangles[i], triangles[j]
    scale = np.maximum(np.abs(a).max(axis=(1, 2)), np.abs(b).max(axis=(1, 2)))
    margin = tolerance + _EPS * scale
    valid = np.ones(len(i), dtype=bool)
    for tri in (a, b):
        u, v = tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]
        area = np.cross(u, v)
        # Let the clipper decide all degenerate and poorly resolved cases.
        valid &= np.sqrt(_dot(area, area)) > margin * (
            np.sqrt(_dot(u, u)) + np.sqrt(_dot(v, v))
        )
    reject = np.zeros(len(i), dtype=bool)
    for common, predicate in ((1, _separate_vertex), (2, _separate_edge)):
        ids = np.flatnonzero(valid & (count == common))
        if len(ids):
            shared = equal[ids]
            reject[ids] = predicate(
                a[ids], b[ids], shared.any(axis=2), shared.any(axis=1), margin[ids]
            )
    ids = np.flatnonzero(valid & (count == 0))
    if len(ids):
        reject[ids] = _separate_disjoint(a[ids], b[ids], margin[ids])
    return ~reject


def clip_pairs(mesh, triangles, low, high, tolerance, budget, state):
    state.update(method="numpy_morton_aabb_float64", bvh_precision_fallback=False)
    for i, j in box_pairs(low, high, tolerance, budget, state):
        keep = unresolved(mesh.faces, triangles, i, j, tolerance)
        state["fast_rejections"] += int(len(i) - np.count_nonzero(keep))
        yield from zip(i[keep].tolist(), j[keep].tolist())
