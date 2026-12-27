"""Recover a strict triangle subset against an explicitly approved solid."""

import numpy as np

from .models import MeshData


def _ranks(mesh):
    # Work in exact coordinate ranks, independent of OBJ/STL numbering.
    used, local = np.unique(mesh.faces.ravel(), return_inverse=True)
    points, order, ranks = np.unique(
        mesh.vertices[used], axis=0, return_index=True, return_inverse=True
    )
    if len(points) != len(used):
        raise ValueError("Coincident indexed vertices make the reference mapping ambiguous")
    return points, used[order], ranks.ravel()[local.ravel()].reshape(-1, 3)


def _keys(triangles):
    ordered = np.ascontiguousarray(np.sort(triangles, axis=1))
    return ordered.view(f"V{ordered.dtype.itemsize * 3}").ravel()


def restore_faces(cleaned, approved, policy):
    """Append only missing triangles, preserving source positions and face order.

    Preconditions: the caller proved cleanup preservation and independently
    verified the closed reference. The candidate and saved bytes still require
    complete oriented equivalence and the entire delivery contract.
    """
    if len(approved.faces) > min(policy.max_faces, len(cleaned.faces) * policy.max_faces_ratio):
        raise ValueError("Reference exceeds the repair policy's face growth limit")
    source_points, source_ids, current = _ranks(cleaned)
    ref_points, _, target = _ranks(approved)
    if not np.array_equal(source_points, ref_points):
        raise ValueError("Restoration requires identical referenced vertex positions in model units")
    old, new = _keys(current), _keys(target)
    if len(np.unique(new)) != len(new) or len(np.unique(old)) != len(old):
        raise ValueError("Restoration requires unambiguous triangle correspondence")
    order = np.argsort(new)
    slots = np.searchsorted(new[order], old)
    if np.any(slots == len(new)) or not np.array_equal(new[order[slots]], old):
        raise ValueError("A retained triangle is absent from the approved reference")
    mapped = order[slots]
    missing = np.ones(len(new), dtype=bool)
    missing[mapped] = False
    # Align cyclic rotations so retained faces change only when winding differs.
    matches = target[mapped]
    starts = np.argmax(matches == current[:, :1], axis=1)
    aligned = np.take_along_axis(matches, (starts[:, None] + np.arange(3)) % 3, axis=1)
    faces = source_ids[np.vstack((aligned, target[missing]))]
    metadata = dict(cleaned.metadata, topology_preserved=False, face_prefix_preserved=True)
    metadata.pop("orientation", None)
    result = MeshData(cleaned.vertices, faces, metadata)
    ids = np.flatnonzero(missing)
    return result, {
        "method": "exact_triangle_subset",
        "retained_faces": len(current),
        "restored_faces": len(ids),
        "original_positions_unchanged": True,
        "reference_face_ids": ids[:24].tolist(),
        "truncated": len(ids) > 24,
    }
