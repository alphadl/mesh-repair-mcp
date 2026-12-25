"""Exact indexed-surface proof for the conservative NumPy cleanup batch."""

import numpy as np

from agentic_mesh.geometry import _has_area

from .backends.numpy_backend import _valid_faces


def cleanup_operations():
    return [{"operation": "clean"}, {"operation": "orient"}]


def _surface(mesh):
    """Canonicalize indexed triangles modulo orientation, duplicates and order."""
    valid = _valid_faces(mesh)
    # Never certify deletion of a tiny real feature rounded to zero by cleanup.
    for face in mesh.faces[~valid]:
        if _has_area(mesh.vertices[face].tolist(), (0, 1, 2)):
            raise ValueError("Cleanup would discard a nonzero-area triangle")
    used, local = np.unique(mesh.faces[valid].ravel(), return_inverse=True)
    positions, inverse = np.unique(mesh.vertices[used], axis=0, return_inverse=True)
    if len(positions) != len(used):
        raise ValueError("Coincident indexed vertices may form an intentional seam")
    triangles = inverse.ravel()[local].reshape(-1, 3)
    return positions, np.unique(np.sort(triangles, axis=1), axis=0)


def check_surface(original, candidate):
    points, faces = _surface(original)
    new_points, new_faces = _surface(candidate)
    if not np.array_equal(points, new_points) or not np.array_equal(faces, new_faces):
        raise ValueError("The repair changed the indexed triangle surface")
