"""Geometry-ordered, budgeted probes of two indexed triangle surfaces."""

from dataclasses import dataclass
from itertools import zip_longest
import math

import numpy as np

from .backends.numpy_backend import _valid_faces


@dataclass(frozen=True)
class SampleSurface:
    """A read-only ordering for queries. Face IDs still address the input."""

    vertices: np.ndarray
    faces: np.ndarray
    face_ids: np.ndarray
    ranks: np.ndarray
    changed: np.ndarray
    changed_vertices: np.ndarray


def _ordered(mesh, ranks):
    # Cyclic rotation keeps the original winding. Do not weld coincident
    # vertices: edge incidence still depends on the original vertex indices.
    keys = ranks[mesh.faces]
    corner = (keys.argmin(axis=1)[:, None] + np.arange(3)) % 3
    keys = np.take_along_axis(keys, corner, axis=1)
    order = np.lexsort(keys.T[::-1])
    faces = np.take_along_axis(mesh.faces, corner, axis=1)[order]
    # Pack triples of integer coordinate ranks for exact, row-wise membership.
    rows = (
        np.ascontiguousarray(keys[order])
        .view(np.dtype((np.void, 3 * keys.dtype.itemsize)))
        .ravel()
    )
    return faces, order, rows


def ordered_pair(candidate, reference):
    """Find changed triangles in both directions, without stable input indices."""
    vertices = np.concatenate((candidate.vertices, reference.vertices))
    _, ranks = np.unique(vertices, axis=0, return_inverse=True)
    a, b = np.split(ranks.ravel(), [len(candidate.vertices)])
    af, ai, ak = _ordered(candidate, a)
    bf, bi, bk = _ordered(reference, b)
    # Compare referenced positions only. An unused vertex on the other side
    # must not hide a new peak or the removal of an old one.
    return (
        SampleSurface(
            candidate.vertices, af, ai, a, ~np.isin(ak, bk), ~np.isin(a, b[bf])
        ),
        SampleSurface(
            reference.vertices, bf, bi, b, ~np.isin(bk, ak), ~np.isin(b, a[af])
        ),
    )


def _feature_faces(faces, normals, vertex_count):
    """Return indices on either side of a crease and at open boundaries."""
    first = faces.ravel()
    second = faces[:, [1, 2, 0]].ravel()
    edges = np.minimum(first, second) * vertex_count + np.maximum(first, second)
    order = np.argsort(edges)
    sorted_edges = edges[order]
    starts = np.r_[0, 1 + np.flatnonzero(sorted_edges[1:] != sorted_edges[:-1])]
    counts = np.diff(np.r_[starts, len(edges)])
    boundary = np.unique(order[starts[counts == 1]] // 3)
    paired = starts[counts == 2]
    left, right = order[paired] // 3, order[paired + 1] // 3
    cosine = np.einsum("ij,ij->i", normals[left], normals[right])
    sharp = cosine < math.cos(math.radians(35))
    return np.unique(np.r_[left[sharp], right[sharp]]), boundary


def _spread(ids, limit):
    if len(ids) <= limit:
        return ids
    return ids[np.linspace(0, len(ids) - 1, limit, dtype=int)]


def _halton(index, base):
    value, fraction = 0.0, 1.0
    while index:
        fraction /= base
        value += fraction * (index % base)
        index //= base
    return value


def sample_surface(surface, count):
    """Interleave targeted face interiors with global vertex and area probes."""
    if count <= 0:
        return []
    ids = np.flatnonzero(_valid_faces(surface))
    triangles = surface.vertices[surface.faces[ids]]
    normals = np.cross(
        triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0]
    )
    areas = np.linalg.norm(normals, axis=1)
    finite = np.isfinite(areas) & (areas > 0)
    if not finite.any():
        return []
    ids, areas = ids[finite], areas[finite]
    triangles = triangles[finite]
    normals = normals[finite] / areas[:, None]
    faces = surface.faces[ids]

    def probe(i, point):
        return point, normals[i], int(surface.face_ids[ids[i]])

    # Probe displaced vertices as well as changed face interiors. A peak can
    # exceed a displacement bound even when all adjacent centroids are below it.
    used = np.unique(faces)
    _, unique = np.unique(surface.ranks[used], return_index=True)
    used = used[unique]
    moved = _spread(used[surface.changed_vertices[used]], count // 8)
    small = len(used) <= count // 2
    # Keep exhaustive vertex coverage on small meshes and reserve global
    # area samples even on meshes with many sharp or open edges.
    area_floor = count // 5 if small else 2 * count // 5
    available = count - (len(used) if small else len(moved)) - area_floor
    changed = np.flatnonzero(surface.changed[ids])
    sharp, boundary = _feature_faces(faces, normals, len(surface.vertices))
    targeted = np.zeros(len(ids), dtype=bool)
    groups = []
    for candidates, limit in (
        (changed, max(1, count // 4) - len(moved)),
        (sharp, count // 5),
        (boundary, 3 * count // 20),
    ):
        chosen = _spread(candidates[~targeted[candidates]], min(limit, available))
        available -= len(chosen)
        targeted[chosen] = True
        groups.append([probe(i, triangles[i].mean(axis=0)) for i in chosen])

    groups.append([(surface.vertices[i], None, None) for i in moved])
    remaining = count - sum(map(len, groups))
    others = used[~np.isin(used, moved)]
    vertices = others if small else _spread(others, min(remaining // 2, available))
    face_count = remaining - len(vertices)
    cumulative = np.cumsum(areas)
    interiors = []
    for i in range(face_count):
        position = (i + 0.5) * cumulative[-1] / face_count
        index = min(int(np.searchsorted(cumulative, position)), len(faces) - 1)
        u, v = math.sqrt(_halton(i + 1, 2)), _halton(i + 1, 3)
        bary = np.asarray([1 - u, u * (1 - v), u * v])
        interiors.append(probe(index, bary @ triangles[index]))
    groups.extend((interiors, [(surface.vertices[i], None, None) for i in vertices]))
    # Even a partial nearest-triangle budget can visit multiple strata.
    return [s for batch in zip_longest(*groups) for s in batch if s is not None]
