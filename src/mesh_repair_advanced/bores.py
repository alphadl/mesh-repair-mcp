"""Nominal circle fits for Z-through bores of a two-plane plate.

STL approximates a circle with straight chords. Diameter here describes the
circle through the rim samples. Clearance between facets is a separate quantity.
"""

import math

import numpy as np

from .arguments import validate_arguments
from .backends.numpy_backend import NumpyBackend

_DEFAULT_TOLERANCE = 0.05
_MAX_BORES = 64


def _target(properties):
    return {
        "type": "object",
        "additionalProperties": False,
        "required": list(properties),
        "properties": {
            **properties,
            "tolerance": {
                "type": "number",
                "minimum": 0,
                "default": _DEFAULT_TOLERANCE,
            },
        },
    }


def bore_schema():
    schema = {
        "type": "array",
        "minItems": 1,
        "maxItems": _MAX_BORES,
        "items": _target(
            {
                "center": {
                    "type": "array",
                    "minItems": 2,
                    "maxItems": 2,
                    "items": {"type": "number"},
                },
                "diameter": {"type": "number", "exclusiveMinimum": 0},
            }
        ),
        "description": "Exact set of round Z through-holes in one flat plate. Absolute tolerance applies to XY center distance and fitted diameter in model units.",
    }

    schema["items"]["properties"].update(
        pin_diameter={
            "type": "number",
            "exclusiveMinimum": 0,
            "description": "Round pin on the requested center. Also set min_radial_clearance.",
        },
        min_radial_clearance={
            "type": "number",
            "minimum": 0,
            "description": "Minimum gap from the pin surface to the actual polygonal wall. Requires pin_diameter.",
        },
    )
    return schema


def spacing_schema():
    schema = _target({"distance": {"type": "number", "exclusiveMinimum": 0}})
    schema["description"] = (
        "Independent XY center spacing for exactly two expected_holes, in model units."
    )
    return schema


def validate_bores(expected_holes, expected_hole_spacing=None):
    validate_arguments(expected_holes, bore_schema(), "expected_holes")
    if any(item["diameter"] <= 0 for item in expected_holes):
        raise ValueError("expected_holes requires positive diameters")
    for item in expected_holes:
        if ("pin_diameter" in item) != ("min_radial_clearance" in item):
            raise ValueError(
                "Each pin_diameter requires min_radial_clearance and vice versa"
            )
        if item.get("pin_diameter", 1) <= 0:
            raise ValueError("pin_diameter must be positive")
    if expected_hole_spacing is not None:
        validate_arguments(
            expected_hole_spacing, spacing_schema(), "expected_hole_spacing"
        )
        if len(expected_holes) != 2 or expected_hole_spacing["distance"] <= 0:
            raise ValueError(
                "expected_hole_spacing requires two expected_holes and a positive distance"
            )


class _Unsupported(ValueError):
    pass


def _cross(a, b):
    return a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]


def _rims(mesh, topology):
    """Trace top openings only after validating the entire extrusion."""
    if not (
        topology["is_closed"]
        and topology["is_manifold"]
        and topology["winding_consistent"]
        and topology["num_components"] == 1
        and not topology["duplicate_faces"]
    ):
        raise _Unsupported("Requires one closed, consistently wound manifold plate.")
    points = mesh.vertices[mesh.faces]
    z = points[:, :, 2]
    low, high = z.min(), z.max()
    # Permit sub-ULP float32 plane jitter relative to the extrusion height.
    depth_epsilon = (high - low) * 1e-7
    upper = high - z <= depth_epsilon
    if low == high or not np.all(upper | (z - low <= depth_epsilon)):
        raise _Unsupported(
            "Requires exactly two Z levels. Blind, stepped or angled features need review."
        )
    top = upper.all(axis=1)
    bottom = ~upper.any(axis=1)
    caps = points[:, :, :2]
    signed = _cross(caps[:, 1] - caps[:, 0], caps[:, 2] - caps[:, 0])
    if not (
        top.any()
        and bottom.any()
        and np.all(signed[top] > 0)
        and np.all(signed[bottom] < 0)
    ):
        raise _Unsupported(
            "Expected outward horizontal faces on both sides of the plate."
        )

    # Every side triangle has one horizontal edge. Its opposite corner must
    # lie directly above/below one endpoint. The two planes must yield exactly
    # the same directed loops, with each edge belonging to a full-height strip.
    walls = ~(top | bottom)
    levels = upper[walls]
    rows, edges = np.where(levels == np.roll(levels, -1, axis=1))
    wall = caps[walls]
    a, b, c = (wall[rows, (edges + i) % 3] for i in range(3))
    if not np.all(np.all(a == c, axis=1) | np.all(b == c, axis=1)):
        raise _Unsupported("A side wall is tapered, twisted or obstructed.")
    links = [{}, {}]
    for start, end, is_top in zip(a, b, levels[rows, edges]):
        # Reverse the top wall edge to follow the top cap's winding.
        start, end = (
            (tuple(end), tuple(start)) if is_top else (tuple(start), tuple(end))
        )
        ring = links[int(is_top)]
        if start in ring:
            raise _Unsupported("Branching or coincident wall contours.")
        ring[start] = end
    loops = links[0]
    if loops != links[1] or set(loops) != set(loops.values()):
        raise _Unsupported("Unmatched through-wall contours.")

    outer = 0
    holes = []
    while loops:
        start, point = loops.popitem()
        loop = [start]
        while point != start:
            loop.append(point)
            point = loops.pop(point)
        rim = np.asarray(loop)
        xy = rim - rim[0]
        area = _cross(xy, np.roll(xy, -1, axis=0)).sum()
        if area == 0:
            raise _Unsupported("Degenerate wall contour.")
        if area > 0:
            outer += 1
        else:
            holes.append(rim)
    if outer != 1:
        raise _Unsupported("Expected one outer plate contour.")
    return holes


def _measure(rim):
    if len(rim) < 12:
        raise _Unsupported("At least 12 rim samples are required per round hole.")
    # Canonicalize the loop start and condition the fit in local coordinates.
    rim = np.roll(rim, -np.lexsort((rim[:, 1], rim[:, 0]))[0], axis=0)
    origin = rim.mean(axis=0)
    scale = np.ptp(rim, axis=0).max()
    xy = (rim - origin) / scale
    matrix = np.column_stack((2 * xy, np.ones(len(xy))))
    fit, _, rank, _ = np.linalg.lstsq(matrix, (xy * xy).sum(axis=1), rcond=None)
    center = origin + scale * fit[:2]
    offsets = rim - center
    radii = np.linalg.norm(offsets, axis=1)
    radius = radii.mean()
    residual = np.max(np.abs(radii - radius))
    angles = np.arctan2(offsets[:, 1], offsets[:, 0])
    steps = (angles - np.roll(angles, -1)) % (2 * math.pi)
    if (
        rank != 3
        or residual > radius * 1e-4
        or not np.all(steps > 0)
        or steps.max() > math.pi / 5
        or not math.isclose(steps.sum(), 2 * math.pi)
    ):
        raise _Unsupported(
            "Rim is noncircular or too sparsely sampled around its circumference."
        )
    return {
        "center": center.tolist(),
        "diameter": float(2 * radius),
        "rim_vertices": len(rim),
        "max_radial_residual": float(residual),
    }


def _pin_clearance(rim, target):
    """Exact segment search on the polygon, using the requested pin axis."""
    start = rim - target["center"]
    end = np.roll(start, -1, axis=0)
    edges = end - start
    t = -(start * edges).sum(axis=1) / (edges * edges).sum(axis=1)
    nearest = start + np.clip(t, 0, 1)[:, None] * edges
    distance = float(np.linalg.norm(nearest, axis=1).min())
    # A distant pin can have a large distance to every edge but sit outside.
    # Half-open ray crossings count a vertex shared by two sides only once.
    crossing = (start[:, 1] > 0) != (end[:, 1] > 0)
    a, delta = start[crossing], edges[crossing]
    hits = a[:, 0] - a[:, 1] / delta[:, 1] * delta[:, 0]
    inside = bool(np.count_nonzero(hits > 0) % 2) and distance > 0
    gap = distance - target["pin_diameter"] / 2 if inside else None
    return {
        "pin_center_inside": inside,
        "radial_clearance": gap,
        "clearance_status": "pass"
        if inside and gap >= target["min_radial_clearance"]
        else "fail",
    }


def _assignment(errors, allowed):
    """Find a one-to-one match, even if two tolerances overlap."""
    owners = {}
    order = np.argsort(errors, axis=1, kind="stable")

    def place(i, seen):
        for j in order[i]:
            if j in seen or not allowed[i, j]:
                continue
            seen.add(j)
            if j not in owners or place(owners[j], seen):
                owners[j] = i
                return True
        return False

    for i in range(len(errors)):
        place(i, set())
    # Pair remaining targets for diagnostic output only.
    unmatched = set(range(len(errors))) - set(owners.values())
    for i in sorted(unmatched):
        j = next(j for j in order[i] if j not in owners)
        owners[j] = i
    return [owners[j] for j in range(len(errors))]


def _compare(actual, rims, expected, spacing):
    centers = np.array([m["center"] for m in actual])
    diameters = np.array([m["diameter"] for m in actual])
    target = np.array([m["center"] for m in expected], dtype=float)
    sizes = np.array([m["diameter"] for m in expected], dtype=float)
    tolerances = [m.get("tolerance", _DEFAULT_TOLERANCE) for m in expected]
    distances = np.linalg.norm(target[:, None] - centers, axis=2)
    diameter_errors = np.abs(sizes[:, None] - diameters)
    errors = np.maximum(distances, diameter_errors)
    allowed = errors <= np.asarray(tolerances)[:, None]
    for i, hole in enumerate(expected):
        if "pin_diameter" in hole:
            for j in np.flatnonzero(allowed[i]):
                allowed[i, j] = (
                    _pin_clearance(rims[j], hole)["clearance_status"] == "pass"
                )
    match = _assignment(errors, allowed)
    for j, i in enumerate(match):
        if "pin_diameter" in expected[i]:
            actual[j].update(_pin_clearance(rims[j], expected[i]))
        actual[j].update(
            expected_index=i,
            center_error=float(distances[i, j]),
            diameter_error=float(diameter_errors[i, j]),
            tolerance=tolerances[i],
            status="pass" if allowed[i, j] else "fail",
        )
    extra = {}
    passed = all(m["status"] == "pass" for m in actual)
    if len(actual) == 2:
        distance = float(np.linalg.norm(centers[0] - centers[1]))
        extra["measured_spacing"] = distance
        if spacing is not None:
            error = abs(distance - spacing["distance"])
            tolerance = spacing.get("tolerance", _DEFAULT_TOLERANCE)
            extra.update(
                spacing_error=error,
                spacing_tolerance=tolerance,
                spacing_status="pass" if error <= tolerance else "fail",
            )
            passed &= error <= tolerance
    return {"status": "pass" if passed else "fail", **extra}


def evaluate_bores(mesh, expected_holes, expected_hole_spacing=None, *, topology=None):
    """Check all bores. Unsupported geometry must not grant delivery."""
    validate_bores(expected_holes, expected_hole_spacing)
    report = {
        "coverage": "two_plane_z_extrusion",
        "expected_count": len(expected_holes),
        "limitations": [
            "Fitted diameter describes the rim samples. Optional pin clearance covers only straight axial insertion into this polygonal bore."
        ],
    }
    try:
        with np.errstate(over="raise", invalid="raise", divide="raise"):
            if topology is None:
                topology = NumpyBackend().inspect(mesh)
            rims = _rims(mesh, topology)
            report["actual_count"] = len(rims)
            if len(rims) != len(expected_holes):
                return {
                    **report,
                    "status": "fail",
                    "details": "Through-hole count differs from the requested count.",
                }
            ordered = sorted(
                ((_measure(r), r) for r in rims), key=lambda pair: pair[0]["center"]
            )
            actual = [m for m, _ in ordered]
            verdict = _compare(
                actual, [r for _, r in ordered], expected_holes, expected_hole_spacing
            )
            return {
                **report,
                **verdict,
                "measurements": actual,
                "details": "Checked fitted centers, diameters and any requested spacing in input coordinates.",
            }
    except _Unsupported as exc:
        return {**report, "status": "unknown", "details": str(exc)}
    except (np.linalg.LinAlgError, ArithmeticError):
        return {
            **report,
            "status": "unknown",
            "details": "Insufficient numerical precision for the plate measurement.",
        }
