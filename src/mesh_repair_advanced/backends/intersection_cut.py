"""Constrained intersection cuts with shared-edge subdivision on indexed sheets.

Crossing surfaces retain separate vertex identities. No inside/outside or
volume classification is performed.
"""

from __future__ import annotations

from collections import defaultdict
import math

import numpy as np

from ..models import BackendUnavailable, MeshData

ACTIONS = ("cut_intersections",)
_MAX_CONSTRAINTS_PER_FACE = 128
_MAX_OUTPUT_ELEMENTS = 8_000_000
_WARNING = (
    "Intersection curves are explicit per-sheet edges only. The original "
    "surface intersection remains; classify/delete faces and bridge or "
    "stitch surfaces as appropriate. No volume or manifold repair is certified."
)


def _runtime():
    try:
        from mathutils import Vector
        from mathutils.geometry import delaunay_2d_cdt
    except ImportError as exc:
        raise BackendUnavailable(
            "Intersection cutting requires Blender mathutils.geometry.delaunay_2d_cdt"
        ) from exc
    return Vector, delaunay_2d_cdt


def _cross2(first, second):
    return float(first[0] * second[1] - first[1] * second[0])


def _verification_summary(report):
    return {
        key: int(report[key])
        for key in ("candidate_count", "tested_pairs", "broadphase_pairs_examined")
    } | {
        "coverage": str(report["coverage"]),
        "truncated": bool(report["truncated"]),
        "method": str(report["method"]),
        "tolerance": float(report["tolerance"]),
    }


def _search(mesh, parameters):
    from ..verification import triangle_intersections

    if float(np.abs(mesh.vertices).max()) > 1e50:
        raise ValueError(
            "Coordinates exceed the numerical range; rescale before intersection cutting"
        )
    lower, upper = mesh.vertices.min(axis=0), mesh.vertices.max(axis=0)
    center = lower / 2 + upper / 2
    scale = float(np.linalg.norm(upper - lower))
    if not math.isfinite(scale) or scale <= 0:
        raise ValueError(
            "cut_intersections requires a finite non-zero mesh bounding-box diagonal"
        )
    max_tests = parameters.get("max_tests", 200_000)
    tolerance = parameters.get("tolerance", 1e-8)
    if (
        float(np.abs(mesh.vertices).max()) * np.finfo(float).eps * 32
        > tolerance * scale
    ):
        raise ValueError(
            "Input-coordinate precision cannot resolve the requested relative tolerance; center/rescale the mesh first"
        )
    normalized = MeshData((mesh.vertices - center) / scale, mesh.faces)
    report = triangle_intersections(
        normalized,
        tolerance=tolerance,
        max_pairs=parameters.get("max_pairs", 100),
        max_tests=max_tests,
        max_broadphase_tests=min(10_000_000, max_tests * 10),
    )
    if report["truncated"]:
        raise ValueError(
            "Intersection search budget is incomplete or pair output is truncated; increase max_pairs/max_tests before cutting"
        )
    if report["degenerate_faces"]:
        raise ValueError(
            "cut_intersections rejects degenerate triangles; clean them first"
        )
    if report["numerical_resolution_limited"]:
        raise ValueError(
            "Intersection search is numerically unresolved at this tolerance; rescale or choose a supported tolerance"
        )
    crossing = []
    contacts = []
    for pair in report["pairs"]:
        relation = pair["relation"]
        if relation == "nonadjacent_contact":
            contacts.append(pair)
        elif (
            relation in ("triangle_crossing", "shared_vertex_crossing")
            and not pair["uncertain"]
        ):
            if len(pair.get("points", ())) != 2:
                raise ValueError(
                    "Verifier did not return a complete non-coplanar intersection segment"
                )
            crossing.append(pair)
        else:
            raise ValueError(
                f"Unsupported or uncertain intersection relation: {relation}; coplanar overlap is not cut"
            )
    # Limited coverage caused only by explicitly returned non-crossing contacts
    # is safe to leave unchanged. Truncation, invalid faces and resolution limits
    # have already been rejected, and every other uncertain relation is rejected.
    if report["coverage"] != "complete_float" and int(report["uncertain_pairs"]) != len(
        contacts
    ):
        raise ValueError(
            "Intersection search coverage is incomplete; no geometry was cut"
        )
    return normalized, center, scale, tolerance, report, crossing, contacts


def _edge_key(a, b):
    return tuple(sorted((int(a), int(b))))


def _on_edge(mesh, face, point, tolerance):
    """Return an indexed edge and fraction for an interior boundary endpoint."""
    if np.any(np.linalg.norm(mesh.vertices[face] - point, axis=1) <= tolerance):
        return None
    hits = []
    for a, b in zip(face, np.roll(face, -1)):
        edge = _edge_key(a, b)
        first, second = mesh.vertices[list(edge)]
        t = _boundary_fraction(point, first, second, tolerance)
        if t is not None:
            hits.append((edge, t))
    if len(hits) > 1:
        raise ValueError("Ambiguous boundary endpoint on multiple original edges")
    return hits[0] if hits else None


def _propagate_edge_splits(mesh, normalized, pairs, contacts, tolerance, vertices):
    """Assign one vertex per split on each original indexed edge and notify both faces."""
    fractions = defaultdict(list)
    endpoint_pairs = []
    for pair in pairs:
        first, second = map(int, pair["faces"])
        if set(mesh.faces[first]) & set(mesh.faces[second]):
            raise ValueError(
                "Crossing faces that already share a vertex have ambiguous sheet identity"
            )
        for point in np.asarray(pair["points"]):
            a = _on_edge(normalized, mesh.faces[first], point, tolerance)
            b = _on_edge(normalized, mesh.faces[second], point, tolerance)
            endpoint_pairs.append((point, first, second, a, b))
            for split in (a, b):
                if split is not None:
                    fractions[split[0]].append(split[1])

    incident = defaultdict(list)
    if fractions:
        for face_id, (a, b, c) in enumerate(mesh.faces):
            for start, end in ((a, b), (b, c), (c, a)):
                edge = _edge_key(start, end)
                if edge in fractions:
                    incident[edge].append((face_id, start < end))

    face_splits = defaultdict(dict)
    edge_report = []
    for edge, values in sorted(fractions.items()):
        owners = incident[edge]
        if len(owners) > 2 or len(owners) == 2 and owners[0][1] == owners[1][1]:
            raise ValueError(
                "Cut propagation requires a consistently wound manifold source edge"
            )
        a, b = normalized.vertices[list(edge)]
        length = np.linalg.norm(b - a)
        world_a, world_b = mesh.vertices[list(edge)]
        ordered = []
        for value in sorted(values):
            if ordered and (value - ordered[-1][0]) * length <= tolerance:
                continue
            index = len(vertices)
            vertices.append((world_a + value * (world_b - world_a)).tolist())
            ordered.append((value, index, a + value * (b - a)))
        for face_id, _ in owners:
            face_splits[face_id][edge] = ordered
        edge_report.append(
            {
                "source_vertex_indices": list(edge),
                "new_vertex_indices": [i for _, i, _ in ordered],
                "incident_source_face_indices": [i for i, _ in owners],
            }
        )

    changed = {int(face) for pair in pairs for face in pair["faces"]} | set(face_splits)
    # Adjacent triangles on the same sheet may only touch the opposite sheet
    # at the known endpoint of a crossing on their neighbor. Other unindexed
    # contacts have no unambiguous correspondence and must remain untouched.
    allowed = defaultdict(list)
    for point, first, second, a, b in endpoint_pairs:
        left = [i for i, _ in incident[a[0]]] if a is not None else [first]
        right = [i for i, _ in incident[b[0]]] if b is not None else [second]
        for i in left:
            for j in right:
                allowed[_edge_key(i, j)].append(point)
    for pair in contacts:
        faces = _edge_key(*pair["faces"])
        if not changed.intersection(faces):
            continue
        points = np.asarray(pair["points"])
        if not len(points) or not any(
            np.all(np.linalg.norm(points - known, axis=1) <= tolerance)
            for known in allowed[faces]
        ):
            raise ValueError(
                "An affected triangle touches an unsupported unindexed contact"
            )
    return changed, face_splits, edge_report


def _require_matching_boundary(source, splits, faces):
    """Check that both incident triangulations will use identical indexed edge chains."""
    from collections import Counter

    counts = Counter(
        _edge_key(a, b) for face in faces for a, b in zip(face, face[1:] + face[:1])
    )
    expected = set()
    for a, b in zip(source, np.roll(source, -1)):
        edge = _edge_key(a, b)
        inserts = [i for _, i, _ in splits.get(edge, ())]
        chain = [edge[0], *inserts, edge[1]]
        expected.update(zip(chain, chain[1:]))
    expected = {_edge_key(a, b) for a, b in expected}
    if (
        any(n > 2 for n in counts.values())
        or {e for e, n in counts.items() if n == 1} != expected
    ):
        raise ValueError(
            "Cut triangulation failed the shared boundary propagation check"
        )


def _line_intersection(first, second, points, epsilon):
    a, b = (points[index] for index in first)
    c, d = (points[index] for index in second)
    direction, other = b - a, d - c
    determinant = _cross2(direction, other)
    if (
        abs(determinant)
        <= np.finfo(float).eps
        * max(float(np.linalg.norm(direction) * np.linalg.norm(other)), 1e-30)
        * 16
    ):
        return None
    first_fraction = _cross2(c - a, other) / determinant
    second_fraction = _cross2(c - a, direction) / determinant
    length = min(float(np.linalg.norm(direction)), float(np.linalg.norm(other)))
    margin = epsilon / max(length, epsilon)
    if (
        not -margin <= first_fraction <= 1 + margin
        or not -margin <= second_fraction <= 1 + margin
    ):
        return None
    return a + first_fraction * direction


def _constraint_chain(start, end, edges):
    adjacency = defaultdict(set)
    for a, b in edges:
        adjacency[a].add(b)
        adjacency[b].add(a)
    previous = {start: None}
    pending = [start]
    while pending:
        current = pending.pop()
        if current == end:
            path = []
            while current is not None:
                path.append(current)
                current = previous[current]
            return path[::-1]
        for neighbor in sorted(adjacency[current]):
            if neighbor not in previous:
                previous[neighbor] = current
                pending.append(neighbor)
    raise ValueError(
        "CDT did not preserve a complete intersection constraint as triangle edges"
    )


def _boundary_fraction(point, first, second, epsilon):
    direction = second - first
    length2 = float(direction @ direction)
    fraction = float((point - first) @ direction) / length2
    nearest = first + np.clip(fraction, 0, 1) * direction
    if np.linalg.norm(point - nearest) <= epsilon:
        return float(np.clip(fraction, 0, 1))
    return None


def _subdivide(triangle, segments, tolerance, boundary_points):
    Vector, cdt = _runtime()
    origin = triangle[0]
    first_edge = triangle[1] - origin
    normal = np.cross(first_edge, triangle[2] - origin)
    normal /= np.linalg.norm(normal)
    u = first_edge / np.linalg.norm(first_edge)
    v = np.cross(normal, u)
    local_scale = max(
        float(np.linalg.norm(triangle[(i + 1) % 3] - triangle[i])) for i in range(3)
    )
    epsilon = tolerance / local_scale
    points = [
        np.array([float((point - origin) @ u), float((point - origin) @ v)])
        / local_scale
        for point in triangle
    ]

    # The first three points retain the exact source corners. All other supplied
    # points are recomputed in double precision rather than accepting Vector's
    # float32 round-trip from the native CDT output.
    def add_point(point):
        projected = (
            np.array([float((point - origin) @ u), float((point - origin) @ v)])
            / local_scale
        )
        for corner in range(3):
            first_corner, second_corner = points[corner], points[(corner + 1) % 3]
            fraction = _boundary_fraction(
                projected, first_corner, second_corner, epsilon
            )
            if fraction is not None:
                projected = first_corner + fraction * (second_corner - first_corner)
                break
        index = next(
            (
                i
                for i, previous in enumerate(points)
                if np.linalg.norm(projected - previous) <= epsilon
            ),
            None,
        )
        if index is None:
            index = len(points)
            points.append(projected)
        return index

    boundary_ids = [add_point(point) for point in boundary_points]
    endpoints = []
    for first, second in segments:
        ids = [add_point(first), add_point(second)]
        if ids[0] == ids[1]:
            raise ValueError(
                "An intersection segment collapses at this tolerance; no cut was accepted"
            )
        endpoints.append(tuple(ids))
    # Explicitly place every boundary endpoint into the input face polygon.
    # A float32 midpoint can otherwise lie just outside its unsplit input edge,
    # leaving a dangling constraint segment outside the CDT's retained faces.
    boundary = []
    for corner in range(3):
        first, second = points[corner], points[(corner + 1) % 3]
        members = []
        for index, point in enumerate(points):
            fraction = _boundary_fraction(point, first, second, epsilon)
            if fraction is not None:
                members.append((fraction, index))
        members.sort()
        boundary.extend(index for _, index in members[:-1])
    if len(boundary) != len(set(boundary)) or len(boundary) < 3:
        raise ValueError(
            "Ambiguous intersection endpoints near the original triangle corners"
        )
    constraints = [
        (boundary[i], boundary[(i + 1) % len(boundary)]) for i in range(len(boundary))
    ]
    first_cut = len(constraints)
    constraints.extend(endpoints)
    coordinates, edges, faces, original_vertices, original_edges, _ = cdt(
        [Vector(tuple(point)) for point in points], constraints, [boundary], 1, epsilon
    )
    if (
        not faces
        or len(faces) > _MAX_OUTPUT_ELEMENTS
        or len(coordinates) > _MAX_OUTPUT_ELEMENTS
    ):
        raise ValueError(
            "CDT produced no triangles or exceeded the output geometry budget"
        )
    incident_constraints = defaultdict(set)
    for (a, b), origins in zip(edges, original_edges):
        known = {index for index in origins if 0 <= index < len(constraints)}
        incident_constraints[a].update(known)
        incident_constraints[b].update(known)
    recovered = []
    corner_ids = []
    input_to_output = {}
    for index, origins in enumerate(original_vertices):
        if origins:
            if any(not 0 <= value < len(points) for value in origins):
                raise ValueError("CDT returned an invalid input-vertex mapping")
            if any(
                np.linalg.norm(points[value] - points[origins[0]]) > epsilon
                for value in origins
            ):
                raise ValueError(
                    "CDT merged distinguishable input vertices; rescale or simplify the cut"
                )
            corner = next((value for value in origins if value < 3), None)
            point = points[corner if corner is not None else origins[0]].copy()
            for value in origins:
                input_to_output[value] = index
        else:
            corner = None
            point = None
            ids = sorted(incident_constraints[index])
            for position, first in enumerate(ids):
                for second in ids[position + 1 :]:
                    point = _line_intersection(
                        constraints[first], constraints[second], points, epsilon
                    )
                    if point is not None:
                        break
                if point is not None:
                    break
            if point is None:
                raise ValueError(
                    "Cannot recover a new CDT intersection in double precision from its constraint mapping"
                )
        recovered.append(point)
        corner_ids.append(corner)
    recovered = np.asarray(recovered, dtype=float)
    triangle2 = np.asarray(points[:3])
    signed_area = _cross2(triangle2[1] - triangle2[0], triangle2[2] - triangle2[0]) / 2
    output_faces = []
    area = 0.0
    face_edges = set()
    for face in faces:
        if (
            len(face) != 3
            or len(set(face)) != 3
            or any(not 0 <= index < len(recovered) for index in face)
        ):
            raise ValueError("CDT produced invalid or non-triangular faces")
        face = list(face)
        a, b, c = recovered[face]
        twice_area = _cross2(b - a, c - a)
        if twice_area == 0 or not math.isfinite(twice_area):
            raise ValueError("CDT produced a degenerate triangle")
        if twice_area < 0:
            face[1], face[2] = face[2], face[1]
        area += abs(twice_area) / 2
        output_faces.append(face)
        face_edges.update(tuple(sorted((face[i], face[(i + 1) % 3]))) for i in range(3))
    if abs(area - signed_area) > max(signed_area * 1e-10, epsilon * 16):
        raise ValueError(
            "CDT subdivision failed the original triangle surface-area check"
        )
    for point in recovered:
        if any(
            _cross2(triangle2[(i + 1) % 3] - triangle2[i], point - triangle2[i])
            < -epsilon * 8
            for i in range(3)
        ):
            raise ValueError("CDT subdivision extends outside the original triangle")
    chains = []
    for offset, (first, second) in enumerate(endpoints, first_cut):
        if first not in input_to_output or second not in input_to_output:
            raise ValueError("CDT lost an intersection endpoint")
        selected_edges = [
            tuple(edge)
            for edge, origins in zip(edges, original_edges)
            if offset in origins and tuple(sorted(edge)) in face_edges
        ]
        path = _constraint_chain(
            input_to_output[first], input_to_output[second], selected_edges
        )
        a, b = points[first], points[second]
        direction = b - a
        length2 = float(direction @ direction)
        for index in path:
            fraction = float((recovered[index] - a) @ direction) / length2
            if (
                not -epsilon * 8 <= fraction <= 1 + epsilon * 8
                or np.linalg.norm(recovered[index] - (a + fraction * direction))
                > epsilon * 8
            ):
                raise ValueError(
                    "CDT constraint edge deviates from the computed intersection segment"
                )
        chains.append(path)
    positions = origin + local_scale * (
        recovered[:, 0, None] * u + recovered[:, 1, None] * v
    )
    boundary_output = [input_to_output[i] for i in boundary_ids]
    if len(set(boundary_output)) != len(boundary_output) or any(
        corner_ids[i] is not None for i in boundary_output
    ):
        raise ValueError("Cut propagation produced ambiguous shared-edge vertices")
    return positions, corner_ids, output_faces, chains, boundary_output


def _check_world_surface(triangle, positions, faces, absolute_tolerance):
    normal = np.cross(triangle[1] - triangle[0], triangle[2] - triangle[0])
    twice_area = float(np.linalg.norm(normal))
    normal /= twice_area
    triangles = positions[np.asarray(faces, dtype=np.int64)]
    output_normals = np.cross(
        triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0]
    )
    if not np.isfinite(output_normals).all() or np.any(output_normals @ normal <= 0):
        raise ValueError(
            "World-coordinate reconstruction degenerates or reverses a subdivided face"
        )
    if float(np.abs((positions - triangle[0]) @ normal).max()) > absolute_tolerance * 8:
        raise ValueError(
            "World-coordinate reconstruction left the original triangle plane"
        )
    perimeter = sum(
        float(np.linalg.norm(triangle[(i + 1) % 3] - triangle[i])) for i in range(3)
    )
    output_area = float(np.linalg.norm(output_normals, axis=1).sum()) / 2
    if abs(output_area - twice_area / 2) > max(
        twice_area * 1e-10, absolute_tolerance * perimeter * 16
    ):
        raise ValueError(
            "World-coordinate reconstruction failed the source surface-area check"
        )


def execute(mesh, operation, parameters=None):
    from ..operations import validate_operation

    if operation not in ACTIONS:
        raise ValueError(f"Unsupported intersection-cut operation: {operation}")
    parameters = validate_operation(operation, parameters)
    if not isinstance(mesh, MeshData):
        raise TypeError("mesh must be MeshData")
    normalized, center, scale, tolerance, report, pairs, contacts = _search(
        mesh, parameters
    )
    by_face = defaultdict(list)
    curves = []
    for pair_index, pair in enumerate(pairs):
        points = np.asarray(pair["points"], dtype=float)
        if points.shape != (2, 3) or not np.isfinite(points).all():
            raise ValueError("Invalid intersection segment from verifier")
        curves.append(
            {
                "source_face_indices": list(map(int, pair["faces"])),
                "points": (center + scale * points).tolist(),
                "sheets": [],
            }
        )
        for face in pair["faces"]:
            by_face[int(face)].append((pair_index, points))
    vertices = mesh.vertices.tolist()
    changed, splits, edge_report = _propagate_edge_splits(
        mesh, normalized, pairs, contacts, tolerance, vertices
    )
    faces = []
    source_mapping = []
    for face_index, source_face in enumerate(mesh.faces):
        if face_index not in changed:
            output_index = len(faces)
            faces.append(source_face.tolist())
            if source_mapping and source_mapping[-1]["kind"] == "identity_run":
                source_mapping[-1]["source_stop"] = face_index + 1
                source_mapping[-1]["output_stop"] = output_index + 1
            else:
                source_mapping.append(
                    {
                        "kind": "identity_run",
                        "source_start": face_index,
                        "source_stop": face_index + 1,
                        "output_start": output_index,
                        "output_stop": output_index + 1,
                    }
                )
            continue
        records = by_face[face_index]
        if len(records) > _MAX_CONSTRAINTS_PER_FACE:
            raise ValueError(
                f"One triangle exceeds the {_MAX_CONSTRAINTS_PER_FACE}-segment CDT complexity budget"
            )
        face_splits = splits.get(face_index, {})
        boundary = [split for edge in face_splits.values() for split in edge]
        if len(boundary) > 2 * _MAX_CONSTRAINTS_PER_FACE:
            raise ValueError(
                "Shared-edge cut propagation exceeds the per-face CDT budget"
            )
        positions, corner_ids, subdivision, chains, boundary_ids = _subdivide(
            normalized.vertices[source_face],
            [points for _, points in records],
            tolerance,
            [point for _, _, point in boundary],
        )
        shared = {i: split[1] for i, split in zip(boundary_ids, boundary)}
        world_positions = np.asarray(
            [
                mesh.vertices[source_face[corner]]
                if corner is not None
                else center + scale * point
                for point, corner in zip(positions, corner_ids)
            ]
        )
        for local, global_id in shared.items():
            world_positions[local] = vertices[global_id]
        _check_world_surface(
            mesh.vertices[source_face], world_positions, subdivision, tolerance * scale
        )
        mapping = []
        for i, (point, corner) in enumerate(zip(world_positions, corner_ids)):
            if corner is not None:
                mapping.append(int(source_face[corner]))
            elif i in shared:
                mapping.append(shared[i])
            else:
                mapping.append(len(vertices))
                vertices.append(point.tolist())
        output_start = len(faces)
        output_faces = [[mapping[i] for i in face] for face in subdivision]
        _require_matching_boundary(source_face, face_splits, output_faces)
        faces.extend(output_faces)
        source_mapping.append(
            {
                "kind": "subdivision",
                "source_start": face_index,
                "source_stop": face_index + 1,
                "output_start": output_start,
                "output_stop": len(faces),
            }
        )
        for (pair_index, _), path in zip(records, chains):
            ids = [mapping[index] for index in path]
            curves[pair_index]["sheets"].append(
                {
                    "source_face_index": face_index,
                    "vertex_indices": ids,
                    "edges": [[a, b] for a, b in zip(ids, ids[1:])],
                }
            )
        if len(vertices) > _MAX_OUTPUT_ELEMENTS or len(faces) > _MAX_OUTPUT_ELEMENTS:
            raise ValueError("Intersection cut exceeds the output geometry budget")
    result = MeshData(
        np.asarray(vertices, dtype=float),
        np.asarray(faces, dtype=np.int64),
        mesh.metadata,
    )
    result.metadata["topology_preserved"] = not bool(changed)
    result.metadata["blender_operation"] = {
        "name": operation,
        "method": "per_triangle_constrained_delaunay_surface_subdivision",
        "scope": "indexed_triangle_sheets",
        "split_source_edges": edge_report,
        "propagated_source_face_indices": sorted(
            changed - set(face for pair in pairs for face in pair["faces"])
        ),
        "relative_tolerance": float(tolerance),
        "absolute_tolerance": float(tolerance * scale),
        "input_verification": _verification_summary(report),
        "changed_source_face_indices": sorted(changed),
        "source_face_mapping": source_mapping,
        "source_face_mapping_range_ends": "exclusive",
        "intersection_curves": curves,
        "ignored_contact_pairs": len(contacts),
        "remaining_topology_warning": _WARNING,
        "limitations": [
            "Floating-point intersection clipping and constrained triangulation are tolerance dependent.",
            "New edge vertices propagate across consistently wound, indexed manifold edges. Ambiguous unindexed contacts are rejected.",
            "Intersection vertices on different sheets deliberately retain separate indices.",
            f"At most {_MAX_CONSTRAINTS_PER_FACE} intersection segments per source triangle.",
            "No inside/outside classification, face removal, surface separation, welding or global self-intersection certificate.",
        ],
    }
    return result
