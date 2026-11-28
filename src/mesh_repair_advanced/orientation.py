"""Closed-shell winding with explicit cavity and disconnected-solid semantics."""

from dataclasses import dataclass
from itertools import combinations

import numpy as np

SHELL_MODES = ("preserve_nested", "solid", "independent")


@dataclass
class _Shell:
    rows: list[int]
    vertices: np.ndarray
    triangles: np.ndarray
    low: np.ndarray
    high: np.ndarray
    sign: int


def _shell(vertices, faces, rows):
    indices, local = np.unique(faces[rows].ravel(), return_inverse=True)
    points = vertices[indices]
    low, high = points.min(axis=0), points.max(axis=0)
    scale = float(np.max(high - low))
    if not np.isfinite(scale) or scale <= 0:
        raise ValueError("Closed-shell extent cannot be resolved in float64")
    coordinates = (points - low) / scale
    triangles = local.reshape(-1, 3)
    a, b, c = coordinates[triangles].transpose(1, 0, 2)
    products = np.einsum("ij,ij->i", a, np.cross(b, c))
    total = products.sum()
    if abs(total) <= 128 * np.finfo(float).eps * max(1.0, np.abs(products).sum()):
        raise ValueError("Closed-shell volume is too close to zero to resolve winding")
    return _Shell(rows, points, triangles, low, high, 1 if total > 0 else -1)


def _contains(outer, inner, remaining):
    """Conservative floating-point certificate for strict convex containment."""
    if not (np.all(outer.low < inner.low) and np.all(inner.high < outer.high)):
        return False
    scale = max(outer.high - outer.low)
    outside = (outer.vertices - outer.low) / scale
    inside = (inner.vertices - outer.low) / scale
    tol = 1e-10
    for corners in outer.triangles:
        remaining[0] -= len(outside) + len(inside)
        if remaining[0] < 0:
            raise ValueError("Solid shell containment exceeds the plane-test budget")
        a, b, c = outside[corners]
        normal = outer.sign * np.cross(b - a, c - a)
        length = np.linalg.norm(normal)
        if not np.isfinite(length) or length <= 64 * np.finfo(float).eps:
            raise ValueError("Shell face plane is too small to resolve containment")
        normal /= length
        if ((outside - a) @ normal).max() > tol:
            raise ValueError(
                "Solid mode requires a convex enclosing shell when bounds overlap"
            )
        if ((inside - a) @ normal).max() >= -tol:
            return False
    return True


def orient_shells(mesh, faces, components, non_closed_faces, flipped_rows, mode):
    """Mutate candidate face winding in-place and return bounded decision metadata."""
    if mode not in SHELL_MODES:
        raise ValueError(f"shell_mode must be one of {SHELL_MODES}")
    shells = []
    for component in components:
        if any(row in non_closed_faces for row in component):
            if mode == "solid":
                raise ValueError("Solid mode requires closed shells")
            continue
        shells.append(_shell(mesh.vertices, faces, component))
    depths = [0] * len(shells)
    preserve = set()
    if mode != "independent":
        if len(shells) * (len(shells) - 1) // 2 > 200_000:
            raise ValueError(
                "Shell orientation exceeds the pair budget; split the asset into parts"
            )
        remaining = [2_000_000]
        for (i, first), (j, second) in combinations(enumerate(shells), 2):
            if (first.high < second.low).any() or (second.high < first.low).any():
                continue
            if mode == "preserve_nested":
                preserve.update((i, j))
            elif _contains(first, second, remaining):
                depths[j] += 1
            elif _contains(second, first, remaining):
                depths[i] += 1
            else:
                raise ValueError(
                    "Solid shell containment is ambiguous: bounds overlap or touch"
                )
    for i, shell in enumerate(shells):
        if i in preserve:
            if flipped_rows.intersection(shell.rows):
                raise ValueError(
                    "Inconsistent winding on potentially nested shells requires an explicit shell_mode"
                )
            continue
        desired = -1 if depths[i] % 2 else 1
        if shell.sign != desired:
            faces[shell.rows] = faces[shell.rows][:, [0, 2, 1]]
    return {
        "shell_mode": mode,
        "closed_shells": len(shells),
        "preserved_overlapping_bounds": len(preserve),
        "cavity_shells": sum(depth % 2 for depth in depths),
    }
