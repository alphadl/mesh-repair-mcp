"""Nominal circle fits for Z-through bores of a straight extrusion.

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


def _check_walls(wall, faces, cap_edges):
    """Certify vertical strips across the whole depth, including internal seams."""
    normals = np.cross(wall[:, 1] - wall[:, 0], wall[:, 2] - wall[:, 0])
    if np.any(normals[:, 2] != 0):
        raise _Unsupported("A side wall is tapered, twisted or obstructed.")

    # A vertical line through a wall triangle can only exit via a nonvertical
    # edge (away from corners). There it must reach a cap or continue in the
    # same vertical plane without folding back. Check every such seam, even
    # when adjacent layers have different triangulations.
    xy = wall[:, :, :2]
    vertical = np.all(xy == np.roll(xy, -1, axis=1), axis=2)
    row, col = np.where(~(vertical | cap_edges))
    u, v = faces[row, col], faces[row, (col + 1) % 3]
    order = np.lexsort((np.maximum(u, v), np.minimum(u, v)))
    a, b = order[::2], order[1::2]
    if not (np.array_equal(u[a], v[b]) and np.array_equal(v[a], u[b])):
        raise _Unsupported("Unmatched side wall edges.")
    if np.any(np.sum(normals[row[a]] * normals[row[b]], axis=1) <= 0):
        raise _Unsupported("A side wall folds back between the plate faces.")


def _contours(wall, on_cap, reverse):
    """Canonical directed cap contours, independent of straight edge splits."""
    rows, cols = np.where(on_cap)
    links = {}
    for a, b in zip(wall[rows, cols, :2], wall[rows, (cols + 1) % 3, :2]):
        start, end = (tuple(b), tuple(a)) if reverse else (tuple(a), tuple(b))
        if start in links:
            raise _Unsupported("Branching or coincident wall contours.")
        links[start] = end
    if set(links) != set(links.values()):
        raise _Unsupported("Unmatched through-wall contours.")

    contours = set()
    while links:
        start, point = links.popitem()
        loop = [start]
        while point != start:
            loop.append(point)
            point = links.pop(point)
        rim = np.asarray(loop)
        edges = np.roll(rim, -1, axis=0) - rim
        prev = np.roll(edges, 1, axis=0)
        straight = _cross(prev, edges) == 0
        if np.any(straight & (np.sum(prev * edges, axis=1) <= 0)):
            raise _Unsupported("Degenerate wall contour.")
        # Only exactly collinear, forward subdivisions can be dropped. They
        # add no geometric detail and must not count as samples of a circle.
        corners = rim[~straight]
        if len(corners) < 3:
            raise _Unsupported("Degenerate wall contour.")
        first = np.lexsort((corners[:, 1], corners[:, 0]))[0]
        contours.add(tuple(map(tuple, np.roll(corners, -first, axis=0))))
    return contours


def _check_cylinders(wall, faces, cap_edges, rims):
    """Accept adaptive triangulations only as samples of nominal cylinders."""
    if not 0 < len(rims) <= _MAX_BORES:
        raise _Unsupported("Unresolved cylindrical wall contours.")
    remaining = np.ones(len(wall), dtype=bool)
    groups = {}
    max_error = 0.0
    min_alignment = 1.0
    for rim in rims:
        fit = _measure(rim)
        radius = fit["diameter"] / 2
        offsets = wall[:, :, :2] - fit["center"]
        lengths = np.linalg.norm(offsets, axis=2)
        # Every vertex in the component must lie on the same fitted cylinder
        # within one part per million of its radius, including interior samples.
        errors = np.abs(lengths - radius)
        on = errors <= radius * 1e-6
        selected = on.all(axis=1)
        if (
            not selected.any()
            or np.any(selected != on.any(axis=1))
            or np.any(selected & ~remaining)
        ):
            raise _Unsupported("A bore wall departs from its fitted cylinder.")
        triangles = wall[selected]
        # A tiny radial waist on an otherwise vertical column must not
        # masquerade as angular resampling within the two endpoint errors.
        xy = triangles[:, :, :2]
        spans = np.linalg.norm(xy - np.roll(xy, -1, axis=1), axis=2)
        if np.any((spans > 0) & (spans <= 2e-6 * radius)):
            raise _Unsupported("Ambiguous near-vertical cylinder edge.")
        normals = np.cross(
            triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0]
        )
        # Require the entire triangle to face the axis. A shelf, fold or
        # reversal breaks the one-to-one radial view from the cylinder axis.
        inward = -np.sum(normals[:, None, :2] * offsets[selected], axis=2)
        scale = np.linalg.norm(normals, axis=1)[:, None] * lengths[selected]
        alignment = float(np.min(inward / scale))
        if alignment < math.cos(math.radians(10)):
            raise _Unsupported("A cylinder facet is too coarse, tilted or folded.")
        max_error = max(max_error, float(errors[selected].max()))
        min_alignment = min(min_alignment, alignment)
        # Identify a bore by its complete set of wall triangles. The sets
        # are disjoint, so their combined storage is linear in the mesh.
        groups[np.flatnonzero(selected).tobytes()] = rim
        remaining[selected] = False
    _check_walls(wall[remaining], faces[remaining], cap_edges[remaining])
    return groups, {
        "coverage": "sampled_z_cylinders",
        "max_wall_radial_residual": max_error,
        "max_wall_normal_angle_degrees": math.degrees(math.acos(min_alignment)),
        "limitations": [
            "Nominal fits only. Each wall vertex must be within 1 ppm of the fitted "
            "radius and each incident facet normal within 10 degrees of inward "
            "radial. Nonzero XY edge spans must exceed 2 ppm of the radius. "
            "No pin clearance or free passage guarantee."
        ],
    }


def _split_contours(contours):
    outer = []
    holes = []
    for loop in contours:
        rim = np.asarray(loop)
        xy = rim - rim[0]
        area = _cross(xy, np.roll(xy, -1, axis=0)).sum()
        if area == 0:
            raise _Unsupported("Degenerate wall contour.")
        if area > 0:
            outer.append(loop)
        else:
            holes.append(rim)
    if len(outer) != 1:
        raise _Unsupported("Expected one outer plate contour.")
    return outer[0], holes


def _rims(mesh, topology, pin_requested):
    """Trace openings only after validating the entire extrusion."""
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
    lower = z - low <= depth_epsilon
    top = upper.all(axis=1)
    bottom = lower.all(axis=1)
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

    sides = ~(top | bottom)
    wall = points[sides]
    at_top = upper[sides] & np.roll(upper[sides], -1, axis=1)
    at_bottom = lower[sides] & np.roll(lower[sides], -1, axis=1)
    cap_edges = at_top | at_bottom
    # Independently sampled rims can meet directly across the full depth.
    # A nonvertical facet requires the cylinder checks even when no vertex
    # lies between the caps. Exterior facets must still be exactly vertical.
    sampled = np.any(signed[sides] != 0)
    if not sampled:
        _check_walls(wall, mesh.faces[sides], cap_edges)
    bottom_loops = _contours(wall, at_bottom, reverse=False)
    top_loops = _contours(wall, at_top, reverse=True)
    outer, holes = _split_contours(bottom_loops)
    if not sampled:
        if bottom_loops != top_loops:
            raise _Unsupported("Unmatched through-wall contours.")
        multi = np.any(~(upper | lower))
        coverage = {"coverage": "multi_level_z_extrusion"} if multi else {}
        return holes, None, coverage
    if pin_requested:
        raise _Unsupported("Pin clearance requires exact vertical wall facets.")

    # A tessellator can sample each circular rim independently. Only accept
    # this for nominal cylindrical measurements, never for the outer outline.
    upper_outer, upper_holes = _split_contours(top_loops)
    if outer != upper_outer or len(holes) != len(upper_holes):
        raise _Unsupported("Unmatched through-wall contours.")
    faces = mesh.faces[sides]
    lower_groups, coverage = _check_cylinders(wall, faces, cap_edges, holes)
    if bottom_loops == top_loops:
        return holes, None, coverage
    upper_groups, other = _check_cylinders(wall, faces, cap_edges, upper_holes)
    if lower_groups.keys() != upper_groups.keys():
        raise _Unsupported("Opposite rims do not certify the same cylindrical walls.")
    for key in ("max_wall_radial_residual", "max_wall_normal_angle_degrees"):
        coverage[key] = max(coverage[key], other[key])
    return list(lower_groups.values()), [upper_groups[k] for k in lower_groups], coverage


def _measure(rim):
    if len(rim) < 12:
        raise _Unsupported("At least 12 rim samples are required per round hole.")
    # Condition the fit in local coordinates.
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
    # Use a single drawing assignment for both ends. Never average away a
    # tolerance miss, even when both fits meet the cylinder residual bound.
    upper = None
    if "upper_rim" in actual[0]:
        upper = np.array([m["upper_rim"]["center"] for m in actual])
        upper_sizes = np.array([m["upper_rim"]["diameter"] for m in actual])
        distances = np.maximum(distances, np.linalg.norm(target[:, None] - upper, axis=2))
        diameter_errors = np.maximum(diameter_errors, np.abs(sizes[:, None] - upper_sizes))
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
        if upper is not None:
            extra["lower_spacing"] = distance
            extra["upper_spacing"] = float(np.linalg.norm(upper[0] - upper[1]))
        if spacing is not None:
            if upper is not None:
                # Older consumers display just measured_spacing. Give them
                # the controlling measurement, including an upper-only miss.
                extra["measured_spacing"] = max(
                    (distance, extra["upper_spacing"]),
                    key=lambda value: abs(value - spacing["distance"]),
                )
            error = abs(extra["measured_spacing"] - spacing["distance"])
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
                topology = NumpyBackend().inspect_topology(mesh)
            rims, upper_rims, coverage = _rims(
                mesh, topology, any("pin_diameter" in h for h in expected_holes)
            )
            report.update(coverage)
            report["actual_count"] = len(rims)
            if len(rims) != len(expected_holes):
                return {
                    **report,
                    "status": "fail",
                    "details": "Through-hole count differs from the requested count.",
                }
            fits = [_measure(r) for r in rims]
            if upper_rims is not None:
                for fit, upper in zip(fits, upper_rims):
                    fit["upper_rim"] = _measure(upper)
            ordered = sorted(zip(fits, rims), key=lambda pair: pair[0]["center"])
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
