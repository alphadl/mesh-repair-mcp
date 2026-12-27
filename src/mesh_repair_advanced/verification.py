"""Independent, budgeted floating-point mesh verification.

Shared-index triangle pairs are examined, not skipped. Surface deviation uses
sampled points against complete target triangles, never vertex nearest-neighbor.
Finite tolerances, search budgets, sampling and ray thickness remain explicit.
Exact oriented-triangle equality can establish zero deviation; general surface
deviation and minimum-thickness bounds remain sampled.
"""

from __future__ import annotations
from dataclasses import dataclass
import heapq
import importlib.util
import math
import numpy as np
from .models import MeshData
from .arguments import validate_arguments
from .bores import bore_schema, evaluate_bores, spacing_schema, validate_bores
from .backends.numpy_backend import NumpyBackend, _valid_faces, intersection_fields
from .sampling import ordered_pair, sample_surface as _sample_surface
from .topology import surface_invariants


def verification_schema():
    number = {"type": "number", "minimum": 0}
    return {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "tolerance": {"type": "number", "exclusiveMinimum": 0, "default": 1e-8},
            "max_pairs": {
                "type": "integer",
                "minimum": 1,
                "maximum": 10000,
                "default": 200,
            },
            "max_tests": {
                "type": "integer",
                "minimum": 1,
                "maximum": 2000000,
                "default": 200000,
            },
            "max_broadphase_tests": {
                "type": "integer",
                "minimum": 1,
                "maximum": 200000000,
                "default": 2000000,
            },
            "surface_samples": {
                "type": "integer",
                "minimum": 1,
                "maximum": 4096,
                "default": 128,
            },
            "max_distance_tests": {
                "type": "integer",
                "minimum": 1,
                "maximum": 10000000,
                "default": 2000000,
            },
            "max_surface_distance": dict(number),
            "max_normal_angle_degrees": {
                "type": "number",
                "minimum": 0,
                "maximum": 180,
            },
            "bounds": {
                "type": "object",
                "additionalProperties": False,
                "required": ["min", "max"],
                "properties": {
                    "min": {
                        "type": "array",
                        "minItems": 3,
                        "maxItems": 3,
                        "items": {"type": "number"},
                    },
                    "max": {
                        "type": "array",
                        "minItems": 3,
                        "maxItems": 3,
                        "items": {"type": "number"},
                    },
                },
            },
            "expected_dimensions": {
                "type": "array",
                "minItems": 3,
                "maxItems": 3,
                "items": dict(number),
            },
            "dimension_tolerance": dict(number),
            "expected_holes": bore_schema(),
            "expected_hole_spacing": spacing_schema(),
            "expected_components": {"type": "integer", "minimum": 1},
            "expected_euler_characteristic": {
                "type": "integer",
                "description": "V - E + F across all manifold components, excluding unused vertices.",
            },
            "expected_genus": {
                "type": "integer",
                "minimum": 0,
                "description": "Sum of genera of closed orientable components. Unknown if any surface is open or invalid.",
            },
            "require_closed": {"type": "boolean", "default": False},
            "min_thickness": {"type": "number", "exclusiveMinimum": 0},
        },
        "description": "All distances use input coordinates. Shared-index contacts are checked; finite surface/thickness samples never certify a global bound. Exact oriented-triangle equality can establish zero surface and face-normal deviation.",
    }


def validate_design_constraints(options):
    """Check relationships not expressible by our JSON Schema subset."""
    if "dimension_tolerance" in options and "expected_dimensions" not in options:
        raise ValueError("dimension_tolerance requires expected_dimensions")
    if "expected_hole_spacing" in options and "expected_holes" not in options:
        raise ValueError("expected_hole_spacing requires expected_holes")
    if "expected_holes" in options:
        validate_bores(options["expected_holes"], options.get("expected_hole_spacing"))


def _integer(value, name, minimum, maximum):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError(f"{name} must be an integer in [{minimum},{maximum}]")
    return value


def _real(value, name, positive=False):
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
        or value < 0
        or positive
        and value <= 0
    ):
        raise ValueError(
            f"{name} must be a finite "
            + ("positive" if positive else "non-negative")
            + " number"
        )
    return float(value)


def _mesh(mesh):
    if not isinstance(mesh, MeshData):
        raise TypeError("mesh must be MeshData")
    value = MeshData(mesh.vertices, mesh.faces, mesh.metadata)
    if np.max(np.abs(value.vertices)) > 1e50:
        raise ValueError(
            "Coordinate magnitude exceeds verifier numerical range; rescale coordinates first"
        )
    return value


def _deduplicate(points, tolerance):
    output = []
    for point in points:
        if not any(np.linalg.norm(point - other) <= tolerance for other in output):
            output.append(np.asarray(point, dtype=float))
    return output


def _slice(triangle, distances, tolerance):
    points = []
    for i in range(3):
        if abs(distances[i]) <= tolerance:
            points.append(triangle[i])
        j = (i + 1) % 3
        if distances[i] * distances[j] < 0:
            fraction = distances[i] / (distances[i] - distances[j])
            points.append(triangle[i] + fraction * (triangle[j] - triangle[i]))
    return _deduplicate(points, tolerance)


def _intersection_interval(first, second, da, db, direction, tolerance):
    """Intersect two plane cuts along their common direction."""
    a = _slice(first, db, tolerance)
    b = _slice(second, da, tolerance)
    if not a or not b:
        return None
    origin = a[0]
    left = [float((point - origin) @ direction) for point in a]
    right = [float((point - origin) @ direction) for point in b]
    lower = max(min(left), min(right))
    upper = min(max(left), max(right))
    if upper < lower - tolerance:
        return None
    return upper - lower, [origin + direction * lower, origin + direction * upper]


def _cross2(a, b):
    return float(a[0] * b[1] - a[1] * b[0])


def _coplanar_polygon(first, second, normal, tolerance):
    drop = int(np.argmax(np.abs(normal)))
    keep = [i for i in range(3) if i != drop]
    origin = first[0, keep]
    polygon = [p[keep].copy() - origin for p in first]
    clip = second[:, keep] - origin
    orientation = 1 if _cross2(clip[1] - clip[0], clip[2] - clip[0]) >= 0 else -1
    for i in range(3):
        a, b = clip[i], clip[(i + 1) % 3]
        edge = b - a
        if not polygon:
            break
        result = []
        previous = polygon[-1]
        previous_distance = orientation * _cross2(edge, previous - a)
        for current in polygon:
            distance = orientation * _cross2(edge, current - a)
            inside, previous_inside = distance >= 0, previous_distance >= 0
            if inside != previous_inside:
                denominator = previous_distance - distance
                if denominator != 0:
                    result.append(
                        previous
                        + (current - previous) * (previous_distance / denominator)
                    )
            if inside:
                result.append(current)
            previous, previous_distance = current, distance
        polygon = _deduplicate(result, tolerance)
    points = []
    for point in polygon:
        value = np.zeros(3)
        value[keep] = point + origin
        value[drop] = (
            first[0, drop]
            - float(np.dot(normal[keep], value[keep] - first[0, keep])) / normal[drop]
        )
        points.append(value)
    area = 0.0
    if len(polygon) >= 3:
        area = (
            abs(
                sum(
                    _cross2(polygon[i], polygon[(i + 1) % len(polygon)])
                    for i in range(len(polygon))
                )
            )
            / 2
        )
    return points, area


def _coplanar_gap(first, second):
    best = float("inf")
    for source, target in ((first, second), (second, first)):
        for point in source:
            for i in range(3):
                a, b = target[i], target[(i + 1) % 3]
                edge = b - a
                length = float(edge @ edge)
                fraction = float((point - a) @ edge) / length if length else 0
                best = min(
                    best,
                    float(np.linalg.norm(point - a - np.clip(fraction, 0, 1) * edge)),
                )
    return best


def _confined_to_shared(points, shared, tolerance):
    if not points or not len(shared):
        return False
    if len(shared) == 1:
        return all(np.linalg.norm(point - shared[0]) <= tolerance for point in points)
    first, second = shared[:2]
    edge = second - first
    denominator = float(edge @ edge)
    if denominator == 0:
        return all(np.linalg.norm(point - first) <= tolerance for point in points)
    for point in points:
        fraction = float((point - first) @ edge) / denominator
        nearest = first + np.clip(fraction, 0, 1) * edge
        if np.linalg.norm(point - nearest) > tolerance:
            return False
    return True


def _separated_on_edge_axis(first, second, na, nb, scale, tolerance):
    """Only a resolved gap can disprove contact between the finite triangles."""
    # Face normals were already tested. Also try edge-edge axes and in-plane
    # edge normals, which remain useful for parallel faces. Any separating
    # direction suffices, so ambiguous axes can safely be discarded.
    a = (np.roll(first, -1, axis=0) - first) / scale
    b = (np.roll(second, -1, axis=0) - second) / scale
    axes = np.vstack(
        (
            np.cross(a[:, None], b[None, :]).reshape(-1, 3),
            np.cross(a, na),
            np.cross(b, nb),
        )
    )
    padding = 64 * np.finfo(float).eps
    lengths = np.linalg.norm(axes, axis=1)
    keep = lengths > padding
    directions = (axes[keep] / lengths[keep, None]).T
    # Center both projections on one vertex so the roundoff margin depends
    # on the pair's span. A gap at or near the specified tolerance is unknown.
    u = (first - first[0]) @ directions
    v = (second - first[0]) @ directions
    gaps = np.maximum(u.min(axis=0) - v.max(axis=0), v.min(axis=0) - u.max(axis=0))
    return np.any(gaps > tolerance + padding * scale)


def _triangle_pair(first, second, shared, tolerance):
    first_normal = np.cross(first[1] - first[0], first[2] - first[0])
    second_normal = np.cross(second[1] - second[0], second[2] - second[0])
    a, b = float(np.linalg.norm(first_normal)), float(np.linalg.norm(second_normal))
    if a == 0 or b == 0:
        return {
            "relation": "degenerate_pair",
            "uncertain": True,
            "violation": False,
            "points": [],
        }
    na, nb = first_normal / a, second_normal / b
    if len(shared) == 3:
        return {
            "relation": "duplicate_triangle",
            "uncertain": False,
            "violation": True,
            "points": first.tolist(),
        }
    # A common vertex must have zero signed distance on both planes,
    # including when other corners use a very different coordinate scale.
    da = (second - (shared[0] if len(shared) else first[0])) @ na
    db = (first - (shared[0] if len(shared) else second[0])) @ nb
    if (
        np.all(da > tolerance)
        or np.all(da < -tolerance)
        or np.all(db > tolerance)
        or np.all(db < -tolerance)
    ):
        return None
    direction = np.cross(na, nb)
    length = float(np.linalg.norm(direction))
    local_scale = max(
        float(np.ptp(np.vstack([first, second]), axis=0).max()), np.finfo(float).tiny
    )
    angular = max(1e-13, min(1e-6, tolerance / local_scale))
    if len(shared) == 2 and length > angular:
        return None
    if len(shared) == 1:
        for triangle, distances in ((second, da), (first, db)):
            others = [
                float(distance)
                for point, distance in zip(triangle, distances)
                if not np.array_equal(point, shared[0])
            ]
            if len(others) == 2 and (
                min(others) > tolerance or max(others) < -tolerance
            ):
                return None
    # A shallow angle can still span more than the linear tolerance across
    # the faces. Neither projection as coplanar nor separation is then proven.
    plane_offset = max(float(np.abs(da).max()), float(np.abs(db).max()))
    if (
        float(da.min()) > 0
        or float(da.max()) < 0
        or float(db.min()) > 0
        or float(db.max()) < 0
        or (length <= angular and plane_offset > tolerance)
    ):
        if not len(shared) and _separated_on_edge_axis(
            first, second, na, nb, local_scale, tolerance
        ):
            return None
        return {
            "relation": "near_plane_contact",
            "uncertain": True,
            "violation": False,
            "points": [],
        }
    if length <= angular:
        # Project only numerically coplanar surfaces. A small non-zero plane
        # separation remains uncertain, rather than becoming a false overlap.
        points, area = _coplanar_polygon(first, second, na, tolerance)
        if not points:
            if _coplanar_gap(first, second) <= tolerance:
                return {
                    "relation": "near_coplanar_contact",
                    "uncertain": True,
                    "violation": False,
                    "points": [],
                }
            return None
        if _confined_to_shared(points, shared, tolerance):
            return None
        uncertainty = (
            length > 1e-13
            or plane_offset > local_scale * np.finfo(float).eps * 32
        )
        positive_area = area > tolerance * tolerance
        return {
            "relation": "coplanar_overlap" if positive_area else "nonadjacent_contact",
            "uncertain": bool(uncertainty or not positive_area),
            "violation": bool(positive_area and not uncertainty),
            "points": [point.tolist() for point in points[:6]],
            "overlap_area_projected": float(area),
        }
    # Two non-coplanar triangles sharing an edge intersect only on that edge.
    if len(shared) == 2:
        return None
    direction /= length
    interval = _intersection_interval(first, second, da, db, direction, tolerance)
    if interval is None:
        return None
    span, points = interval
    if _confined_to_shared(points, shared, tolerance):
        return None
    # A near-plane corner can be far from the true cut along the line
    # of intersection. Expanding a point contact into a long segment is
    # useful for finding candidates, but cannot establish a crossing.
    if span > tolerance and any(
        np.any((d != 0) & (np.abs(d) <= tolerance)) for d in (da, db)
    ):
        refined = _intersection_interval(first, second, da, db, direction, 0.0)
        if refined is None or refined[0] <= tolerance:
            return {
                "relation": "near_plane_contact",
                "uncertain": True,
                "violation": False,
                "points": [],
            }
        span, points = refined
    return {
        "relation": "shared_vertex_crossing"
        if len(shared) == 1 and span > tolerance
        else "triangle_crossing"
        if span > tolerance
        else "nonadjacent_contact",
        "uncertain": bool(span <= tolerance),
        "violation": bool(span > tolerance),
        "points": [point.tolist() for point in points],
    }


def _broad_pairs(mesh, triangles, minimum, maximum, tolerance, maximum_tests, state):
    """Conservative sphere queries in Blender, otherwise a float64 AABB sweep."""
    tree = None
    margin = (
        max(float(np.max(np.abs(mesh.vertices))), 1) * np.finfo(np.float32).eps * 64
        + tolerance
    )
    longest = np.linalg.norm(triangles[:, [1, 2, 0]] - triangles, axis=2).max(axis=1)
    area2 = np.linalg.norm(
        np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0]),
        axis=1,
    )
    heights = np.divide(area2, longest, out=np.zeros_like(area2), where=longest > 0)
    float32_safe = bool(np.all(heights > margin * 16))
    state["bvh_precision_fallback"] = not float32_safe
    try:
        if (
            float32_safe
            and len(triangles) <= 250000
            and importlib.util.find_spec("bpy") is not None
        ):
            from mathutils.bvhtree import BVHTree
            from mathutils import Vector

            tree = BVHTree.FromPolygons(
                [Vector(tuple(v)) for v in mesh.vertices],
                mesh.faces.tolist(),
                all_triangles=True,
                epsilon=0,
            )
    except (ImportError, ValueError, RuntimeError):
        tree = None
    if tree is not None:
        state["method"] = "blender_bvh_padded_bounding_spheres"
        # mathutils BVH coordinates are float32. Inflate the query sphere for
        # conversion/query rounding before applying float64 AABB filtering.
        for current, triangle in enumerate(triangles):
            center = (minimum[current] + maximum[current]) / 2
            radius = (
                float(np.linalg.norm(maximum[current] - minimum[current])) / 2 + margin
            )
            try:
                near = tree.find_nearest_range(Vector(tuple(center)), radius)
            except (ValueError, RuntimeError):
                state["stopped"] = True
                state["query_error"] = True
                return
            state["queries"] += 1
            for other in sorted(
                {
                    int(item[2])
                    for item in near
                    if item[2] is not None and int(item[2]) < current
                }
            ):
                if state["examined"] >= maximum_tests:
                    state["stopped"] = True
                    return
                state["examined"] += 1
                if np.any(maximum[other] < minimum[current] - tolerance) or np.any(
                    maximum[current] < minimum[other] - tolerance
                ):
                    continue
                yield other, current
        return
    state["method"] = "aabb_sweep_float64"
    axis = int(np.argmax(np.ptp((minimum + maximum) / 2, axis=0)))
    order = np.argsort(minimum[:, axis], kind="stable")
    active = []
    for current_value in order:
        current = int(current_value)
        active = [
            other
            for other in active
            if maximum[other, axis] >= minimum[current, axis] - tolerance
        ]
        for other in active:
            if state["examined"] >= maximum_tests:
                state["stopped"] = True
                return
            state["examined"] += 1
            if np.any(maximum[other] < minimum[current] - tolerance) or np.any(
                maximum[current] < minimum[other] - tolerance
            ):
                continue
            yield tuple(sorted((other, current)))
        active.append(current)


def triangle_intersections(
    mesh, max_pairs=200, max_tests=200000, tolerance=1e-8, max_broadphase_tests=2000000
):
    """Conservative AABB sweep + triangle clipping, including shared-index pairs.

    Normal shared-edge/shared-vertex contact is excluded only after geometry is
    examined. Narrow tests, broad comparisons and returned pairs are bounded.
    ``complete_float`` means this floating-point search completed at the stated
    tolerance, not an exact certificate. Near-tolerance ambiguity remains limited.
    """
    return _intersection_search(
        mesh, max_pairs, max_tests, tolerance, max_broadphase_tests, accelerated=True
    )


def _intersection_search(
    mesh, max_pairs, max_tests, tolerance, max_broadphase_tests, *, accelerated
):
    mesh = _mesh(mesh)
    _integer(max_pairs, "max_pairs", 1, 10000)
    _integer(max_tests, "max_tests", 1, 2000000)
    _integer(max_broadphase_tests, "max_broadphase_tests", 1, 200000000)
    tolerance = _real(tolerance, "tolerance", True)
    triangles = mesh.vertices[mesh.faces]
    minimum = triangles.min(axis=1)
    maximum = triangles.max(axis=1)
    pairs = []
    found = 0
    violations = 0
    tested = 0
    uncertain = 0
    stopped = False
    broad = {"examined": 0, "stopped": False, "queries": 0, "fast_rejections": 0}
    generator = _broad_pairs
    if accelerated and len(triangles) >= 256:
        from .intersection_index import clip_pairs

        generator = clip_pairs
    for first, second in generator(
        mesh, triangles, minimum, maximum, tolerance, max_broadphase_tests, broad
    ):
        if tested >= max_tests:
            stopped = True
            break
        tested += 1
        shared_ids = np.intersect1d(mesh.faces[first], mesh.faces[second])
        result = _triangle_pair(
            triangles[first], triangles[second], mesh.vertices[shared_ids], tolerance
        )
        if result is None:
            continue
        if len(shared_ids) == 1 and generator is _broad_pairs:
            # The scalar clipper can round a contact beyond the common
            # vertex on a skew fan. Check the same separating-plane witness
            # as the batched path before emitting a finding.
            from .intersection_index import unresolved

            if not unresolved(
                mesh.faces, triangles, np.array([first]), np.array([second]), tolerance
            )[0]:
                continue
        found += 1
        uncertain += bool(result["uncertain"])
        violations += bool(result["violation"])
        if result["violation"] and violations == 1 and len(pairs) == max_pairs:
            # Keep evidence for a failure even if earlier ambiguities
            # already exhausted the sample. Counts cover the full search.
            pairs.pop()
        if len(pairs) < max_pairs:
            pairs.append(
                {
                    "faces": [first, second],
                    "vertex_indices": mesh.faces[[first, second]].tolist(),
                    "shared_vertex_indices": shared_ids.tolist(),
                    **result,
                    "intersection_points": result["points"],
                    "segment_points": result["points"]
                    if result["relation"]
                    in ("triangle_crossing", "shared_vertex_crossing")
                    else None,
                }
            )
            if result["violation"] and violations == 1:
                pairs.insert(0, pairs.pop())
    reasons = []
    if stopped:
        reasons.append("narrowphase_budget")
    if broad["stopped"]:
        reasons.append("query_error" if broad.get("query_error") else "broadphase_budget")
    stopped = stopped or broad["stopped"]
    invalid = int((~_valid_faces(mesh)).sum())
    lengths = np.linalg.norm(triangles[:, [1, 2, 0]] - triangles, axis=2).ravel()
    positive = lengths[lengths > 0]
    areas2 = np.linalg.norm(
        np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0]),
        axis=1,
    )
    longest = lengths.reshape((-1, 3)).max(axis=1)
    heights = np.divide(areas2, longest, out=np.zeros_like(areas2), where=longest > 0)
    # Unused points have no triangle boxes, plane cuts or projections. Their
    # magnitude cannot reduce the resolution of the indexed surface search.
    coordinate_scale = max(abs(float(minimum.min())), abs(float(maximum.max())))
    resolution_limited = bool(
        coordinate_scale * np.finfo(float).eps * 32 > tolerance
        or len(positive)
        and tolerance >= float(positive.min()) * 0.1
        or np.any(heights <= tolerance * 10)
    )
    if uncertain:
        reasons.append("ambiguous_contacts")
    if invalid:
        reasons.append("degenerate_faces")
    if resolution_limited:
        reasons.append("numerical_resolution")
    return {
        "method": "triangle_clipping_float64",
        "broadphase": broad["method"],
        "face_index_base": 0,
        "pairs": pairs,
        "candidate_count": found,
        "violation_count_at_least": violations,
        "violation_count": violations,
        "uncertain_pairs": uncertain,
        "tested_pairs": tested,
        "search_complete": not stopped,
        "budget_exhausted": stopped and not broad.get("query_error", False),
        "fast_rejections": broad["fast_rejections"],
        "internal_box_tests": broad.get("internal_box_tests", 0),
        "leaf_parent_tests": broad.get("leaf_parent_tests", 0),
        "broadphase_pairs_examined": broad["examined"],
        "bvh_queries": broad["queries"],
        "bvh_precision_fallback": broad["bvh_precision_fallback"],
        "total_possible_pairs": len(mesh.faces) * (len(mesh.faces) - 1) // 2,
        "coverage": "limited" if reasons else "complete_float",
        "coverage_reasons": reasons,
        "truncated": stopped or found > len(pairs),
        "degenerate_faces": invalid,
        "tolerance": tolerance,
        "numerical_resolution_limited": resolution_limited,
        "budget": {
            "max_tests": max_tests,
            "max_broadphase_tests": max_broadphase_tests,
            "max_pairs": max_pairs,
        },
        "limitations": [
            "Floating-point, tolerance-dependent intersection detection; not an exact certificate.",
            "Near-coplanar/point-contact ambiguities and degenerate triangles are reported as limited.",
            "Shared-index triangles require a geometric separation witness or clipping.",
            "Blender BVH sphere queries use a float32 rounding margin and float64 AABB filtering; they are not exact predicates.",
        ],
    }


@dataclass(frozen=True)
class _SurfaceHit:
    squared_distance: float
    normal: np.ndarray
    point: np.ndarray
    face: int


def _closest_on_faces(point, triangles, face_ids):
    """Evaluate point-to-triangle distances for a leaf, including its edges."""
    a, b, c = triangles[:, 0], triangles[:, 1], triangles[:, 2]
    normals = np.cross(b - a, c - a)
    normal2 = np.einsum("ij,ij->i", normals, normals)
    valid = np.isfinite(normal2) & (normal2 > np.finfo(float).tiny)
    if not np.any(valid):
        return None

    candidates = []
    edges = ((a, b), (b, c), (c, a))
    for first, last in edges:
        edge = last - first
        length2 = np.einsum("ij,ij->i", edge, edge)
        position = np.divide(
            np.einsum("ij,ij->i", point - first, edge),
            length2,
            out=np.zeros_like(length2),
            where=length2 > 0,
        )
        candidates.append(first + np.clip(position, 0, 1)[:, None] * edge)

    # Halfspaces avoid the cancellation of a Gram determinant on skinny faces.
    height = np.einsum("ij,ij->i", point - a, normals) / np.where(valid, normal2, 1)
    projection = point - height[:, None] * normals
    interior = valid.copy()
    for first, last in edges:
        interior &= (
            np.einsum("ij,ij->i", np.cross(last - first, projection - first), normals)
            >= 0
        )
    candidates.append(projection)

    offsets = np.stack(candidates) - point
    distances = np.einsum("kij,kij->ki", offsets, offsets)
    distances[-1, ~interior] = np.inf
    distances[:, ~valid] = np.inf
    distances[~np.isfinite(distances)] = np.inf
    if not np.isfinite(distances).any():
        return None
    closest_kinds = np.argmin(distances, axis=0)
    closest_distances = distances[closest_kinds, np.arange(len(face_ids))]
    # Equal distances must yield the same face and normal under every tree layout.
    tied = np.flatnonzero(closest_distances == closest_distances.min())
    i = tied[np.argmin(face_ids[tied])]
    return _SurfaceHit(
        float(closest_distances[i]),
        normals[i] / math.sqrt(normal2[i]),
        candidates[closest_kinds[i]][i],
        int(face_ids[i]),
    )


@dataclass
class _DistanceNode:
    lower: np.ndarray
    upper: np.ndarray
    children: tuple[int, ...] = ()
    faces: np.ndarray | None = None

    def lower_bound(self, point):
        offset = np.maximum(np.maximum(self.lower - point, point - self.upper), 0.0)
        return float(offset @ offset) * (1 - 8 * np.finfo(float).eps)


class _TriangleDistanceIndex:
    """Float64 AABB hierarchy reused for all samples directed at one target."""

    def __init__(self, mesh):
        self.triangles = np.asarray(mesh.vertices[mesh.faces], dtype=np.float64)
        lower = self.triangles.min(axis=1)
        upper = self.triangles.max(axis=1)
        centers = (lower + upper) * 0.5
        self.nodes = []

        def build(ids):
            low, high = lower[ids].min(axis=0), upper[ids].max(axis=0)
            # Round outward to keep equal-distance candidates on a box boundary.
            padding = np.maximum(np.abs(low), np.abs(high)) * (16 * np.finfo(float).eps)
            node = _DistanceNode(
                np.nextafter(low - padding, -np.inf),
                np.nextafter(high + padding, np.inf),
            )
            index = len(self.nodes)
            self.nodes.append(node)
            if len(ids) <= 8:
                node.faces = ids
            else:
                coordinates = centers[ids]
                axis = np.argmax(np.ptp(coordinates, axis=0))
                midpoint = len(ids) // 2
                partition = ids[np.argpartition(coordinates[:, axis], midpoint)]
                node.children = (
                    build(partition[:midpoint]),
                    build(partition[midpoint:]),
                )
            return index

        build(np.arange(len(self.triangles)))

    def nearest(self, point, budget):
        """Return (proven nearest hit, triangle tests consumed, search completed)."""
        queue = [(0.0, 0)]
        best = None
        tested = 0
        while queue:
            bound, index = heapq.heappop(queue)
            if best is not None and bound > best.squared_distance:
                break
            node = self.nodes[index]
            if node.faces is None:
                for child in node.children:
                    lower = self.nodes[child].lower_bound(point)
                    if best is None or lower <= best.squared_distance:
                        heapq.heappush(queue, (lower, child))
                continue
            ids = node.faces
            count = min(len(ids), budget - tested)
            if count:
                batch = ids[:count]
                hit = _closest_on_faces(point, self.triangles[batch], batch)
                if hit is not None and (
                    best is None
                    or (hit.squared_distance, hit.face)
                    < (best.squared_distance, best.face)
                ):
                    best = hit
            tested += count
            if count < len(ids):
                # A local upper bound could be larger than the true distance.
                # Discard it so a budget stop cannot cause a false violation.
                return None, tested, False
        return best, tested, True


def _zero_deviation(face_count, samples, budget):
    """Evidence from equal oriented triangles, not a finite sampling estimate."""
    return {
        "method": "exact_oriented_triangle_equivalence",
        "spatial_index": None,
        "coverage": "exact_oriented_triangles",
        "max_distance": 0.0,
        "p95_distance": 0.0,
        "normal_max_angle_degrees": 0.0,
        "normal_p95_angle_degrees": 0.0,
        "normal_samples_tested": 0,
        "triangles_compared": face_count,
        "directions": [
            {
                "direction": direction,
                "samples_requested": samples,
                "samples_tested": 0,
                "triangle_distance_tests": 0,
                "budget_exhausted": False,
                "coverage": "exact_oriented_triangles",
            }
            for direction in ("candidate_to_reference", "reference_to_candidate")
        ],
        "budget": budget,
        "worst_samples": [],
        "limitations": [
            "Exact equality of finite input coordinates and oriented triangles, including multiplicity; no tolerance or welding is applied.",
            "Surface equality ignores unused vertices, index labels and face order. Topology, intersections and other requested checks remain independent.",
            "This establishes matching face-interior normals, not a unique normal at edges or vertices. Materials and other asset attributes are outside this check.",
        ],
    }


def _surface_deviation(mesh, reference, samples, budget):
    results = []
    directions = []
    remaining = budget
    same_count = len(mesh.faces) == len(reference.faces)
    valid = same_count and _valid_faces(mesh).all() and _valid_faces(reference).all()
    if valid and np.array_equal(mesh.vertices, reference.vertices) and np.array_equal(
        mesh.faces, reference.faces
    ):
        return _zero_deviation(len(mesh.faces), samples, budget)
    mesh, reference = ordered_pair(mesh, reference)
    # Shared coordinate ranks are exact and cyclic rotation preserves winding.
    # Compare the complete sorted rows, rather than set membership, so a changed
    # multiplicity or one reversed triangle cannot produce an equality proof.
    if valid and np.array_equal(
        mesh.ranks[mesh.faces], reference.ranks[reference.faces]
    ):
        return _zero_deviation(len(mesh.faces), samples, budget)
    pairs = (
        ("candidate_to_reference", mesh, reference),
        ("reference_to_candidate", reference, mesh),
    )
    for index, (label, source, target) in enumerate(pairs):
        allocated = remaining // (2 - index)
        consumed = 0
        measured = 0
        exhausted = False
        if allocated:
            tree = _TriangleDistanceIndex(target)
            for point, normal, source_face in _sample_surface(source, samples):
                hit, used, completed = tree.nearest(point, allocated - consumed)
                consumed += used
                if not completed:
                    exhausted = True
                    break
                if hit is None:
                    continue
                angle = None
                if normal is not None:
                    # atan2 is well conditioned even for coincident normals on
                    # a tilted plane, where acos(dot) amplifies rounding noise.
                    angle = math.degrees(
                        math.atan2(
                            float(np.linalg.norm(np.cross(normal, hit.normal))),
                            float(normal @ hit.normal),
                        )
                    )
                results.append(
                    {
                        "direction": label,
                        "point": point.tolist(),
                        "nearest_point": hit.point.tolist(),
                        "distance": math.sqrt(hit.squared_distance),
                        "source_face": source_face,
                        "target_face": int(target.face_ids[hit.face]),
                        "normal_angle_degrees": angle,
                    }
                )
                measured += 1
        else:
            exhausted = True
        remaining -= consumed
        directions.append(
            {
                "direction": label,
                "samples_requested": samples,
                "samples_tested": measured,
                "triangle_distance_tests": consumed,
                "budget_exhausted": exhausted,
                "coverage": "sampled"
                if measured == samples
                else "limited"
                if measured
                else "unavailable",
            }
        )

    distances = [x["distance"] for x in results]
    angles = [
        x["normal_angle_degrees"]
        for x in results
        if x["normal_angle_degrees"] is not None
    ]
    return {
        "method": "bidirectional_surface_samples_to_full_target_triangles",
        "spatial_index": "float64_triangle_aabb",
        "coverage": "sampled"
        if all(row["coverage"] == "sampled" for row in directions)
        else "limited",
        "max_distance": max(distances) if distances else None,
        "p95_distance": float(np.quantile(distances, 0.95)) if distances else None,
        "normal_max_angle_degrees": max(angles) if angles else None,
        "normal_p95_angle_degrees": float(np.quantile(angles, 0.95))
        if angles
        else None,
        "normal_samples_tested": len(angles),
        "directions": directions,
        "budget": budget,
        "worst_samples": sorted(results, key=lambda x: x["distance"], reverse=True)[
            :10
        ],
        "limitations": [
            "Distances use complete target triangles. The budget counts direct triangle evaluations.",
            "Samples prioritize changed triangles, creases and open boundaries. The p95 is over probes, not surface area.",
            "Finite source-surface samples do not certify a global surface Hausdorff or normal-angle bound.",
            "Vertex samples do not contribute normal angles because edge/corner normals are ambiguous.",
        ],
    }


def _thickness(mesh, samples, tolerance):
    if importlib.util.find_spec("bpy") is None:
        return {
            "coverage": "unavailable",
            "min_ray_distance": None,
            "samples_tested": 0,
            "limitations": [
                "Thickness ray candidates require Blender BVH; no thickness is inferred."
            ],
        }
    from mathutils.bvhtree import BVHTree
    from mathutils import Vector

    tree = BVHTree.FromPolygons(
        [Vector(tuple(v)) for v in mesh.vertices],
        mesh.faces.tolist(),
        all_triangles=True,
        epsilon=0,
    )
    candidates = []
    diagonal = float(np.linalg.norm(np.ptp(mesh.vertices, axis=0)))
    epsilon = max(tolerance * 4, diagonal * 1e-8)
    face_ids = np.flatnonzero(_valid_faces(mesh))
    face_ids = (
        face_ids[
            np.linspace(0, len(face_ids) - 1, min(samples, len(face_ids)), dtype=int)
        ]
        if len(face_ids)
        else face_ids
    )
    for index in face_ids:
        triangle = mesh.vertices[mesh.faces[index]]
        normal = np.cross(triangle[1] - triangle[0], triangle[2] - triangle[0])
        normal /= np.linalg.norm(normal)
        point = triangle.mean(axis=0)
        for sign in (-1, 1):
            direction = Vector(tuple(normal * sign))
            origin = Vector(tuple(point)) + direction * epsilon
            hit, hit_normal, face, distance = tree.ray_cast(origin, direction)
            if (
                hit is not None
                and face != index
                and distance > epsilon
                and float(Vector(tuple(normal)) @ hit_normal) < -0.01
            ):
                candidates.append(
                    {
                        "source_face": int(index),
                        "opposite_face": int(face),
                        "distance": float(distance + epsilon),
                        "point": point.tolist(),
                    }
                )
    return {
        "method": "sampled_opposed_normal_rays",
        "coverage": "sampled",
        "min_ray_distance": min((x["distance"] for x in candidates), default=None),
        "samples_tested": len(face_ids),
        "ray_candidates": sorted(candidates, key=lambda x: x["distance"])[:20],
        "limitations": [
            "Normal-ray distances are local opposed-surface candidates, not global minimum wall thickness.",
            "Finite samples can miss thin regions; curvature, cavities and contact surfaces require task-aware interpretation.",
        ],
    }


def verify_mesh(mesh, reference=None, options=None):
    """Run independently selected checks and return pass/fail/unknown evidence.

    Unsupported options are rejected. Equal oriented triangles prove zero
    deviation. Otherwise a finite sampled constraint with no found violation
    remains unknown, with sampled_pass=True, rather than a global pass.
    """
    mesh = _mesh(mesh)
    reference = _mesh(reference) if reference is not None else None
    if options is None:
        options = {}
    if not isinstance(options, dict):
        raise ValueError("options must be an object")
    schema = verification_schema()["properties"]
    extra = set(options) - set(schema)
    if extra:
        raise ValueError(
            "Unsupported verification options: " + ", ".join(sorted(extra))
        )
    defaults = {
        "tolerance": 1e-8,
        "max_pairs": 200,
        "max_tests": 200000,
        "max_broadphase_tests": 2000000,
        "surface_samples": 128,
        "max_distance_tests": 2000000,
        "require_closed": False,
    }
    settings = defaults | options
    for key in (
        "max_pairs",
        "max_tests",
        "max_broadphase_tests",
        "surface_samples",
        "max_distance_tests",
    ):
        _integer(settings[key], key, schema[key]["minimum"], schema[key]["maximum"])
    tolerance = _real(settings["tolerance"], "tolerance", True)
    for key in ("max_surface_distance", "max_normal_angle_degrees", "min_thickness"):
        if key in settings:
            _real(settings[key], key, key == "min_thickness")
    if settings.get("max_normal_angle_degrees", 0) > 180:
        raise ValueError("max_normal_angle_degrees must not exceed180")
    if type(settings["require_closed"]) is not bool:
        raise ValueError("require_closed must be boolean")
    if "expected_components" in settings:
        _integer(settings["expected_components"], "expected_components", 1, 8000000)
    for key in ("expected_euler_characteristic", "expected_genus"):
        if key in settings and type(settings[key]) is not int:
            raise ValueError(f"{key} must be an integer")
    if settings.get("expected_genus", 0) < 0:
        raise ValueError("expected_genus must be non-negative")
    for key in (
        "expected_dimensions",
        "dimension_tolerance",
        "expected_holes",
        "expected_hole_spacing",
    ):
        if key in settings:
            validate_arguments(settings[key], schema[key], key)
    validate_design_constraints(settings)
    diagnostics = NumpyBackend().inspect_topology(mesh)
    diagnostics.update(surface_invariants(mesh, diagnostics))
    checks = {}
    metrics = {"topology": diagnostics}
    invalid = (
        diagnostics["degenerate_faces"]
        + diagnostics["duplicate_faces"]
        + diagnostics["non_manifold_edges"]
        + diagnostics["non_manifold_vertices"]
    )
    checks["topology"] = {
        "status": "fail"
        if invalid
        or not diagnostics["is_orientable"]
        or not diagnostics["winding_consistent"]
        else "pass",
        "coverage": "combinatorial_float",
        "details": "Degenerate/duplicate faces, manifold incidence, orientability and consistent winding checked.",
    }
    intersections = triangle_intersections(
        mesh,
        settings["max_pairs"],
        settings["max_tests"],
        tolerance,
        settings["max_broadphase_tests"],
    )
    diagnostics.update(intersection_fields(intersections))
    metrics["intersections"] = intersections
    checks["self_intersections"] = {
        "status": "fail"
        if intersections["violation_count_at_least"]
        else "unknown"
        if intersections["coverage"] != "complete_float"
        else "pass",
        "coverage": intersections["coverage"],
        "details": "Includes shared-index triangles. Only geometric separation or clipping excludes normal shared contact.",
    }
    if settings["require_closed"]:
        checks["closed"] = {
            "status": "pass" if diagnostics["is_closed"] else "fail",
            "boundary_edges": diagnostics["boundary_edges"],
            "coverage": "combinatorial",
        }
    if "expected_components" in settings:
        checks["components"] = {
            "status": "pass"
            if diagnostics["num_components"] == settings["expected_components"]
            else "fail",
            "expected": settings["expected_components"],
            "actual": diagnostics["num_components"],
            "coverage": "combinatorial",
        }
    for name, scope in (
        (
            "euler_characteristic",
            "Requires a manifold triangle surface without duplicate or degenerate faces.",
        ),
        (
            "genus",
            "Requires all components to be closed orientable manifold surfaces without duplicate or degenerate faces.",
        ),
    ):
        key = "expected_" + name
        if key in settings:
            actual = diagnostics[name]
            checks[name] = {
                "status": "unknown"
                if actual is None
                else "pass"
                if actual == settings[key]
                else "fail",
                "expected": settings[key],
                "actual": actual,
                "coverage": "unavailable" if actual is None else "combinatorial",
                "details": scope,
            }
    if "expected_dimensions" in settings:
        expected = np.asarray(settings["expected_dimensions"], dtype=np.float64)
        actual = np.ptp(mesh.vertices[np.unique(mesh.faces)], axis=0)
        absolute = settings.get("dimension_tolerance", 1e-8)
        passed = bool(np.all(np.abs(actual - expected) <= absolute))
        checks["dimensions"] = {
            "status": "pass" if passed else "fail",
            "coverage": "vertices_referenced_by_faces",
            "expected": expected.tolist(),
            "actual": actual.tolist(),
            "absolute_tolerance": absolute,
        }
    if "expected_holes" in settings:
        checks["holes"] = evaluate_bores(
            mesh,
            settings["expected_holes"],
            settings.get("expected_hole_spacing"),
            topology=diagnostics,
        )
    if "bounds" in settings:
        from .localization import _bounds

        lower, upper = _bounds(settings["bounds"])
        actual_min = mesh.vertices.min(axis=0)
        actual_max = mesh.vertices.max(axis=0)
        contained = bool(
            np.all(actual_min >= lower - tolerance)
            and np.all(actual_max <= upper + tolerance)
        )
        checks["bounds"] = {
            "status": "pass" if contained else "fail",
            "coverage": "all_vertices",
            "actual_min": actual_min.tolist(),
            "actual_max": actual_max.tolist(),
            "requested": {"min": lower.tolist(), "max": upper.tolist()},
        }
    distance_required = (
        "max_surface_distance" in settings or "max_normal_angle_degrees" in settings
    )
    if reference is not None:
        deviation = _surface_deviation(
            mesh, reference, settings["surface_samples"], settings["max_distance_tests"]
        )
        metrics["surface_distance"] = deviation
        exact = deviation["coverage"] == "exact_oriented_triangles"
        if "max_surface_distance" in settings:
            value = deviation["max_distance"]
            failed = (
                value is not None
                and value > settings["max_surface_distance"] + tolerance
            )
            checks["surface_distance"] = {
                "status": "fail" if failed else "pass" if exact else "unknown",
                "sampled_pass": not exact and value is not None and not failed,
                "exact_pass": exact and not failed,
                "coverage": deviation["coverage"],
                "threshold": settings["max_surface_distance"],
                "sampled_max": value,
            }
        if "max_normal_angle_degrees" in settings:
            value = deviation["normal_max_angle_degrees"]
            failed = (
                value is not None
                and value > settings["max_normal_angle_degrees"] + 1e-7
            )
            checks["normal_deviation"] = {
                "status": "fail" if failed else "pass" if exact else "unknown",
                "sampled_pass": not exact and value is not None and not failed,
                "exact_pass": exact and not failed,
                "coverage": deviation["coverage"],
                "threshold": settings["max_normal_angle_degrees"],
                "sampled_max_degrees": value,
            }
    elif distance_required:
        checks["reference_constraints"] = {
            "status": "unknown",
            "coverage": "unavailable",
            "details": "A reference mesh is required for surface distance or normal deviation constraints.",
        }
    if "min_thickness" in settings:
        if not diagnostics["is_closed"] or not diagnostics["winding_consistent"]:
            thickness = {
                "coverage": "unavailable",
                "min_ray_distance": None,
                "samples_tested": 0,
                "limitations": [
                    "Thickness candidates require closed consistently wound geometry."
                ],
            }
        else:
            thickness = _thickness(mesh, settings["surface_samples"], tolerance)
        metrics["wall_thickness"] = thickness
        value = thickness["min_ray_distance"]
        failed = value is not None and value < settings["min_thickness"] - tolerance
        checks["minimum_thickness"] = {
            "status": "fail" if failed else "unknown",
            "sampled_pass": value is not None and not failed,
            "coverage": thickness["coverage"],
            "threshold": settings["min_thickness"],
            "minimum_normal_ray_candidate": value,
        }
    status = (
        "fail"
        if any(check["status"] == "fail" for check in checks.values())
        else "unknown"
        if any(check["status"] == "unknown" for check in checks.values())
        else "pass"
    )
    return {
        "schema_version": "1.0",
        "status": status,
        "fingerprint": mesh.fingerprint(),
        "reference_fingerprint": reference.fingerprint()
        if reference is not None
        else None,
        "checks": checks,
        "metrics": metrics,
        "options": settings,
        "coverage": {
            "intersection_search": intersections["coverage"],
            "surface_distance": metrics.get("surface_distance", {}).get(
                "coverage", "not_requested"
            ),
            "thickness": metrics.get("wall_thickness", {}).get(
                "coverage", "not_requested"
            ),
        },
        "limitations": [
            "Geometric predicates use float64 and an explicit absolute coordinate tolerance. Exact oriented-triangle equality establishes only zero reference deviation, not an exact certificate for other geometric checks.",
            "Passing sampled surface or thickness observations does not prove global bounds.",
            "Geometric checks do not decide task intent, manufacturability, material integrity or assembly function.",
        ],
    }
