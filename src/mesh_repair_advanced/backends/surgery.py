"""Explicit, copy-only local mesh surgery for transaction-based repair.

These operators are deliberately finite and conservative. They are not general
curvature reconstruction, and temporary open surfaces need an enclosing repair
transaction before acceptance. Edge IDs refer to lexicographically sorted unique
undirected input edges. No current Blender scene object is edited.
"""

from __future__ import annotations

from collections import defaultdict
import math
import numpy as np

from ..models import MeshData, BackendUnavailable

ACTIONS = (
    "delete_faces",
    "split_edges",
    "collapse_edges",
    "flip_edges",
    "bisect_plane",
    "bridge_boundaries",
    "stitch_boundaries",
    "fill_patch",
)
_ALLOWED = {
    "delete_faces": {"region", "remove_unused_vertices"},
    "split_edges": {"edge_indices"},
    "collapse_edges": {"edge_indices", "max_length"},
    "flip_edges": {"edge_indices"},
    "bisect_plane": {"plane_co", "plane_no", "clear_inner", "clear_outer", "region"},
    "bridge_boundaries": {"loop_a", "loop_b", "twist_offset"},
    "stitch_boundaries": {"loop_a", "loop_b", "twist_offset", "max_distance"},
    "fill_patch": {"loop", "fair_iterations"},
}
_LIMIT = 8_000_000


def _runtime():
    try:
        import bmesh

        return bmesh
    except ImportError as exc:
        raise BackendUnavailable("Surgery requires Blender Python / bmesh") from exc


def _number(value, name, positive=False):
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
        or positive
        and value <= 0
    ):
        raise ValueError(
            f"{name} must be a finite " + ("positive " if positive else "") + "number"
        )
    return float(value)


def _boolean(value, name):
    if type(value) is not bool:
        raise ValueError(f"{name} must be boolean")
    return value


def _indices(value, name, length, minimum=1):
    if (
        not isinstance(value, list)
        or not minimum <= len(value) <= min(_LIMIT, length)
        or any(type(i) is not int or not 0 <= i < length for i in value)
        or len(set(value)) != len(value)
    ):
        raise ValueError(f"{name} must contain distinct indices within [0,{length})")
    return value


def _edges(mesh):
    return np.unique(
        np.sort(
            np.concatenate(
                [mesh.faces[:, [0, 1]], mesh.faces[:, [1, 2]], mesh.faces[:, [2, 0]]]
            ),
            axis=1,
        ),
        axis=0,
    )


def _edge_selection(mesh, parameters):
    edges = _edges(mesh)
    indices = _indices(parameters.get("edge_indices"), "edge_indices", len(edges))
    if len(indices) > 100_000:
        raise ValueError("One surgery operation accepts at most 100000 selected edges")
    return indices, [tuple(map(int, edge)) for edge in edges[indices]]


def _incidence(mesh):
    edges = defaultdict(list)
    for index, face in enumerate(mesh.faces):
        for a, b in ((face[0], face[1]), (face[1], face[2]), (face[2], face[0])):
            a, b = int(a), int(b)
            edges[tuple(sorted((a, b)))].append((index, a, b))
    return edges


def _clean_input(mesh):
    from .numpy_backend import NumpyBackend

    report = NumpyBackend().inspect_topology(mesh)
    if report["duplicate_faces"] or report["degenerate_faces"]:
        raise ValueError(
            "This operator requires distinct nondegenerate triangles; clean or delete invalid faces first"
        )
    return report


def _build(mesh):
    bmesh = _runtime()
    _clean_input(mesh)
    # Native BMesh coordinates are float32. Fail before calling native topology
    # operators if coordinate magnitude/precision would collapse a valid face.
    from .numpy_backend import _valid_faces

    with np.errstate(over="ignore", invalid="ignore"):
        native_positions = np.asarray(mesh.vertices, dtype=np.float32)
    if not np.isfinite(native_positions).all():
        raise ValueError(
            "Coordinates exceed Blender float32 range; normalize the input coordinate frame first"
        )
    if not _valid_faces(MeshData(native_positions, mesh.faces)).all():
        raise ValueError(
            "Blender coordinate precision would collapse source triangles; recenter/rescale the input first"
        )
    bm = bmesh.new()
    try:
        origin = bm.verts.layers.int.new("__surgery_original_vertex")
        for i, position in enumerate(mesh.vertices):
            vertex = bm.verts.new(tuple(position))
            vertex[origin] = i
        bm.verts.ensure_lookup_table()
        for face in mesh.faces:
            bm.faces.new([bm.verts[int(i)] for i in face])
        bm.verts.index_update()
        bm.faces.index_update()
        return bm, origin
    except Exception:
        bm.free()
        raise


def _export(bm, origin, source, overrides=None):
    bmesh = _runtime()
    if any(len(face.verts) != 3 for face in bm.faces):
        bmesh.ops.triangulate(bm, faces=list(bm.faces))
    bm.verts.index_update()
    bm.faces.index_update()
    overrides = overrides or {}
    positions = []
    for vertex in bm.verts:
        if hash(vertex) in overrides:
            position = overrides[hash(vertex)]
        else:
            index = vertex[origin]
            if 0 <= index < len(source.vertices) and np.array_equal(
                np.asarray(vertex.co),
                np.asarray(source.vertices[index], dtype=np.float32),
            ):
                position = source.vertices[index]
            else:
                position = vertex.co[:]
        positions.append(position)
    return (
        np.asarray(positions, dtype=np.float64).reshape((-1, 3)),
        np.asarray(
            [[v.index for v in face.verts] for face in bm.faces], dtype=np.int64
        ).reshape((-1, 3)),
    )


def _finish(source, vertices, faces, operation, details=None):
    if len(vertices) > _LIMIT or len(faces) > _LIMIT:
        raise ValueError("Surgery output exceeds 8 million elements")
    if not len(faces):
        raise ValueError("Surgery would remove every surface face; input retained")
    result = MeshData(vertices, faces, source.metadata)
    preserved = len(vertices) == len(source.vertices) and np.array_equal(
        faces, source.faces
    )
    result.metadata["topology_preserved"] = preserved
    result.metadata["blender_operation"] = {
        "name": operation,
        "topology_changed": not preserved,
        "coordinate_space": "input_local",
        "edge_indexing": "lexicographically_sorted_unique_undirected_input_edges",
        **(details or {}),
    }
    return result


def _check_surface(source, result, *, closed=False, preserve_faces=False):
    from .numpy_backend import NumpyBackend

    before = NumpyBackend().inspect_topology(source)
    after = NumpyBackend().inspect_topology(result)
    if preserve_faces and len(result.faces) != len(source.faces):
        raise ValueError("Requested surgery would delete or duplicate faces")
    for metric in (
        "duplicate_faces",
        "degenerate_faces",
        "non_manifold_edges",
        "non_manifold_vertices",
    ):
        if after[metric] > before[metric]:
            raise ValueError(f"Surgery would introduce {metric}")
    if closed and (not after["is_closed"] or not after["is_manifold"]):
        raise ValueError("Edge collapse would violate the closed-manifold precondition")
    if before["winding_consistent"] and not after["winding_consistent"]:
        raise ValueError("Surgery would introduce inconsistent face winding")
    return result


def _boundary_loop(mesh, value, name):
    loop = _indices(value, name, len(mesh.vertices), minimum=3)
    if len(loop) > 4096:
        raise ValueError(
            "Boundary surgery is limited to loops with at most 4096 vertices"
        )
    incidence = _incidence(mesh)
    boundary_neighbors = defaultdict(set)
    directions = []
    for (a, b), attached in incidence.items():
        if len(attached) == 1:
            boundary_neighbors[a].add(b)
            boundary_neighbors[b].add(a)
    for a, b in zip(loop, loop[1:] + loop[:1]):
        attached = incidence.get(tuple(sorted((a, b))), [])
        if len(attached) != 1:
            raise ValueError(f"{name} must follow complete existing boundary edges")
        if len(boundary_neighbors[a]) != 2:
            raise ValueError(f"{name} passes through an ambiguous boundary junction")
        directions.append(1 if attached[0][1:] == (a, b) else -1)
    if len(set(directions)) != 1:
        raise ValueError(f"{name} has inconsistent incident face winding; orient first")
    return loop, directions[0]


def _loop_pair(mesh, parameters):
    a, sign_a = _boundary_loop(mesh, parameters.get("loop_a"), "loop_a")
    b, sign_b = _boundary_loop(mesh, parameters.get("loop_b"), "loop_b")
    if len(a) != len(b) or set(a) & set(b):
        raise ValueError(
            "Boundary loops must have equal lengths and no shared vertices"
        )
    if sign_a == sign_b:
        raise ValueError(
            "Boundary ordering must follow opposite incident winding; reverse loop_b explicitly"
        )
    twist = parameters.get("twist_offset", 0)
    if type(twist) is not int or abs(twist) > len(a):
        raise ValueError(
            "twist_offset must be an integer no larger than the loop length"
        )
    twist %= len(a)
    b = b[twist:] + b[:twist]
    return a, b, sign_a


def _delete_faces(mesh, parameters):
    from ..localization import resolve_region

    if "region" not in parameters:
        raise ValueError("delete_faces requires an explicit region")
    region = resolve_region(mesh, parameters["region"])
    selected = region["face_indices"]
    if not selected:
        raise ValueError("Region contains no faces to delete")
    mask = np.ones(len(mesh.faces), dtype=bool)
    mask[selected] = False
    faces = mesh.faces[mask]
    vertices = mesh.vertices.copy()
    if _boolean(
        parameters.get("remove_unused_vertices", False), "remove_unused_vertices"
    ) and len(faces):
        used = np.unique(faces)
        mapping = np.full(len(vertices), -1, dtype=np.int64)
        mapping[used] = np.arange(len(used))
        vertices = vertices[used]
        faces = mapping[faces]
    return _finish(
        mesh,
        vertices,
        faces,
        "delete_faces",
        {"deleted_face_indices": selected, "region_fingerprint": region["fingerprint"]},
    )


def _split_edges(mesh, parameters):
    bmesh = _runtime()
    indices, selected = _edge_selection(mesh, parameters)
    bm, origin = _build(mesh)
    try:
        lookup = {
            tuple(sorted((edge.verts[0][origin], edge.verts[1][origin]))): edge
            for edge in bm.edges
        }
        old_vertices = {hash(vertex): vertex[origin] for vertex in bm.verts}
        expected_midpoints = {
            pair: (mesh.vertices[pair[0]] + mesh.vertices[pair[1]]) / 2
            for pair in selected
        }
        selected_incidence = defaultdict(set)
        for pair in selected:
            for index in pair:
                selected_incidence[index].add(pair)
        bmesh.ops.subdivide_edges(
            bm,
            edges=[lookup[pair] for pair in selected],
            cuts=1,
            use_grid_fill=False,
            use_single_edge=True,
        )
        new_vertices = [
            vertex for vertex in bm.verts if hash(vertex) not in old_vertices
        ]
        if len(new_vertices) != len(selected):
            raise ValueError(
                "Subdivision did not produce exactly one midpoint per selected edge"
            )
        overrides = {}
        matched = []
        for vertex in new_vertices:
            adjacent = {
                old_vertices[hash(edge.other_vert(vertex))]
                for edge in vertex.link_edges
                if hash(edge.other_vert(vertex)) in old_vertices
            }
            candidates = {
                pair
                for index in adjacent
                for pair in selected_incidence[index]
                if set(pair) <= adjacent
            }
            candidates = sorted(candidates)
            if len(candidates) > 1:
                # Geometric ties can occur in crossing/overlapping input edges.
                # Refuse an ambiguous correspondence rather than invent one.
                native = np.asarray(vertex.co, dtype=float)
                error = [
                    float(
                        np.linalg.norm(
                            np.asarray(expected_midpoints[pair], dtype=np.float32)
                            - native
                        )
                    )
                    for pair in candidates
                ]
                minimum = min(error)
                candidates = [
                    pair for pair, value in zip(candidates, error) if value == minimum
                ]
            if not candidates or len(candidates) > 1:
                raise ValueError(
                    "Could not identify a unique source edge for a subdivision midpoint"
                )
            pair = candidates[0]
            matched.append(pair)
            overrides[hash(vertex)] = expected_midpoints[pair]
        if set(matched) != set(selected) or len(set(matched)) != len(matched):
            raise ValueError("Subdivision midpoint mapping is not one-to-one")
        vertices, faces = _export(bm, origin, mesh, overrides)
        incidence = _incidence(mesh)
        expected_faces = len(mesh.faces) + sum(
            len(incidence[pair]) for pair in selected
        )
        if len(faces) != expected_faces:
            raise ValueError(
                "Subdivision changed surface coverage beyond the selected edge splits"
            )
        result = _finish(
            mesh,
            vertices,
            faces,
            "split_edges",
            {
                "input_edge_indices": indices,
                "semantics": "edge_subdivision",
                "inserted_midpoints": len(new_vertices),
                "source_surface_preserved": True,
                "creates_disconnected_seams": False,
            },
        )
        return _check_surface(mesh, result)
    finally:
        bm.free()


def _collapse_edges(mesh, parameters):
    bmesh = _runtime()
    indices, selected = _edge_selection(mesh, parameters)
    report = _clean_input(mesh)
    if (
        not report["is_closed"]
        or not report["is_manifold"]
        or not report["winding_consistent"]
    ):
        raise ValueError(
            "collapse_edges currently requires a closed manifold consistently wound triangular surface"
        )
    flattened = [v for pair in selected for v in pair]
    if len(set(flattened)) != len(flattened):
        raise ValueError("Selected collapse edges must not share vertices")
    maximum = (
        None
        if "max_length" not in parameters
        else _number(parameters["max_length"], "max_length", True)
    )
    incidence = _incidence(mesh)
    neighbors = defaultdict(set)
    for a, b in incidence:
        neighbors[a].add(b)
        neighbors[b].add(a)
    for a, b in selected:
        attached = incidence[a, b]
        opposite = {
            int(vertex)
            for face, _, _ in attached
            for vertex in mesh.faces[face]
            if vertex not in (a, b)
        }
        if len(attached) != 2 or neighbors[a] & neighbors[b] != opposite:
            raise ValueError(
                "Selected edge does not satisfy the manifold link condition"
            )
        if (
            maximum is not None
            and np.linalg.norm(mesh.vertices[a] - mesh.vertices[b]) > maximum
        ):
            raise ValueError("Selected edge exceeds max_length")
    bm, origin = _build(mesh)
    overrides = {}
    try:
        handles = {index: vertex for index, vertex in enumerate(bm.verts)}
        for a, b in selected:
            va, vb = handles[a], handles[b]
            edge = bm.edges.get((va, vb))
            if edge is None:
                raise ValueError(
                    "A selected edge became invalid after an earlier collapse"
                )
            target = (mesh.vertices[a] + mesh.vertices[b]) / 2
            bmesh.ops.collapse(bm, edges=[edge], uvs=False)
            survivors = [vertex for vertex in (va, vb) if vertex.is_valid]
            if len(survivors) != 1:
                raise ValueError("Collapse did not retain a uniquely mapped vertex")
            survivors[0].co = tuple(target)
            overrides[hash(survivors[0])] = target
        vertices, faces = _export(bm, origin, mesh, overrides)
        if len(faces) != len(mesh.faces) - 2 * len(selected):
            raise ValueError(
                "Collapse would remove additional faces or create duplicate triangles"
            )
        return _check_surface(
            mesh,
            _finish(
                mesh,
                vertices,
                faces,
                "collapse_edges",
                {
                    "input_edge_indices": indices,
                    "max_length": maximum,
                    "placement": "edge_midpoint",
                },
            ),
            closed=True,
        )
    finally:
        bm.free()


def _flip_edges(mesh, parameters):
    bmesh = _runtime()
    indices, selected = _edge_selection(mesh, parameters)
    _clean_input(mesh)
    incidence = _incidence(mesh)
    vertices = [v for pair in selected for v in pair]
    if len(set(vertices)) != len(vertices):
        raise ValueError("Selected flip edges must not share vertices")
    expected = []
    expected_normals = []
    for a, b in selected:
        attached = incidence[a, b]
        if len(attached) != 2:
            raise ValueError(
                "Edge flipping only supports an interior edge with two triangles"
            )
        if attached[0][1:] == attached[1][1:]:
            raise ValueError("Orient the two incident triangles before flipping")
        c, d = [
            next(int(v) for v in mesh.faces[face] if v not in (a, b))
            for face, _, _ in attached
        ]
        if c == d or tuple(sorted((c, d))) in incidence:
            raise ValueError(
                "The opposite edge already exists or opposite vertices coincide"
            )
        normals = []
        for face, _, _ in attached:
            x, y, z = mesh.vertices[mesh.faces[face]]
            normal = np.cross(y - x, z - x)
            normals.append(normal / np.linalg.norm(normal))
        if np.dot(normals[0], normals[1]) <= 0:
            raise ValueError(
                "Cannot flip across an inverted or sharply folded triangle pair"
            )
        expected.append(tuple(sorted((c, d))))
        expected_normals.append(normals[0] + normals[1])
    bm, origin = _build(mesh)
    try:
        lookup = {
            tuple(sorted((edge.verts[0][origin], edge.verts[1][origin]))): edge
            for edge in bm.edges
        }
        for pair in selected:
            output = bmesh.ops.rotate_edges(bm, edges=[lookup[pair]], use_ccw=False)
            if not output.get("edges"):
                raise ValueError("Blender refused a non-flippable edge")
        vertices, faces = _export(bm, origin, mesh)
        resulting = {
            tuple(map(int, edge)) for edge in _edges(MeshData(vertices, faces))
        }
        if not all(pair in resulting for pair in expected):
            raise ValueError("Edge flip did not create the requested opposite diagonal")
        candidate_incidence = _incidence(MeshData(vertices, faces))
        for pair, reference_normal in zip(expected, expected_normals):
            for face_index, _, _ in candidate_incidence[pair]:
                x, y, z = vertices[faces[face_index]]
                if np.dot(np.cross(y - x, z - x), reference_normal) <= 0:
                    raise ValueError(
                        "Opposite diagonal would invert a triangle or leave a concave patch"
                    )
        result = _finish(
            mesh,
            vertices,
            faces,
            "flip_edges",
            {
                "input_edge_indices": indices,
                "opposite_edges": [list(e) for e in expected],
            },
        )
        return _check_surface(mesh, result, preserve_faces=True)
    finally:
        bm.free()


def _bisect_plane(mesh, parameters):
    bmesh = _runtime()

    def vector(name):
        values = parameters.get(name)
        if not isinstance(values, list) or len(values) != 3:
            raise ValueError(f"{name} must be a three-number list")
        return np.asarray([_number(v, name) for v in values], dtype=np.float64)

    point, normal = vector("plane_co"), vector("plane_no")
    length = float(np.linalg.norm(normal))
    if np.max(np.abs(point)) > np.finfo(np.float32).max:
        raise ValueError("plane_co exceeds Blender coordinate range")
    if not math.isfinite(length) or length == 0:
        raise ValueError("plane_no must be nonzero")
    normal /= length
    inner = _boolean(parameters.get("clear_inner", False), "clear_inner")
    outer = _boolean(parameters.get("clear_outer", False), "clear_outer")
    if inner and outer:
        raise ValueError("clear_inner and clear_outer cannot both be true")
    selected = None
    if "region" in parameters:
        from ..localization import resolve_region, component_regions

        selected = resolve_region(mesh, parameters["region"])
        if inner or outer:
            requested = set(selected["face_indices"])
            for component in component_regions(mesh):
                face_ids = set(component["face_indices"])
                if requested & face_ids and not face_ids <= requested:
                    raise ValueError(
                        "Clearing a plane in a partial connected patch is unsupported; select whole components"
                    )
    bm, origin = _build(mesh)
    try:
        if selected is None:
            geometry = list(bm.verts) + list(bm.edges) + list(bm.faces)
        else:
            bm.faces.ensure_lookup_table()
            chosen = [bm.faces[index] for index in selected["face_indices"]]
            if not chosen:
                raise ValueError("Selected region has no faces")
            geometry = (
                list({v for f in chosen for v in f.verts})
                + list({e for f in chosen for e in f.edges})
                + chosen
            )
        output = bmesh.ops.bisect_plane(
            bm,
            geom=geometry,
            dist=0.0,
            plane_co=tuple(point),
            plane_no=tuple(normal),
            clear_inner=inner,
            clear_outer=outer,
            use_snap_center=False,
        )
        vertices, faces = _export(bm, origin, mesh)
        return _finish(
            mesh,
            vertices,
            faces,
            "bisect_plane",
            {
                "plane_co": point.tolist(),
                "plane_no": normal.tolist(),
                "clear_inner": inner,
                "clear_outer": outer,
                "cut_elements": len(output.get("geom_cut", [])),
                "region_boundary_faces_may_retriangulate": selected is not None,
                "cap_created": False,
                "may_create_boundaries": inner or outer,
            },
        )
    finally:
        bm.free()


def _bridge_boundaries(mesh, parameters):
    bmesh = _runtime()
    a, b, sign = _loop_pair(mesh, parameters)
    bm, origin = _build(mesh)
    try:
        bm.verts.ensure_lookup_table()
        created = []
        for i in range(len(a)):
            j = (i + 1) % len(a)
            quad = [a[i], a[j], b[j], b[i]]
            if sign > 0:
                quad.reverse()
            x, y, z, w = mesh.vertices[quad]
            first = np.cross(y - x, z - x)
            second = np.cross(z - x, w - x)
            if (
                np.linalg.norm(first) == 0
                or np.linalg.norm(second) == 0
                or np.dot(first, second) <= 0
            ):
                raise ValueError(
                    "Explicit loop correspondence creates a degenerate or inverted bridge quad"
                )
            try:
                created.append(bm.faces.new([bm.verts[index] for index in quad]))
            except ValueError as exc:
                raise ValueError(
                    "Bridge would create a duplicate or invalid patch face"
                ) from exc
        bmesh.ops.triangulate(bm, faces=created)
        vertices, faces = _export(bm, origin, mesh)
        result = _finish(
            mesh,
            vertices,
            faces,
            "bridge_boundaries",
            {
                "loop_size": len(a),
                "twist_offset": parameters.get("twist_offset", 0),
                "created_triangles": len(faces) - len(mesh.faces),
                "limitation": "Equal-cardinality explicit correspondence only; inspect possible geometric crossings.",
            },
        )
        return _check_surface(mesh, result)
    finally:
        bm.free()


def _stitch_boundaries(mesh, parameters):
    bmesh = _runtime()
    a, b, _ = _loop_pair(mesh, parameters)
    maximum = _number(parameters.get("max_distance"), "max_distance", True)
    distances = np.linalg.norm(mesh.vertices[a] - mesh.vertices[b], axis=1)
    if np.any(distances > maximum):
        raise ValueError(
            "An explicit boundary pair exceeds max_distance; no approximate nearest pairing is inferred"
        )
    bm, origin = _build(mesh)
    overrides = {}
    try:
        bm.verts.ensure_lookup_table()
        left = [bm.verts[index] for index in a]
        right = [bm.verts[index] for index in b]
        for index, (va, vb) in enumerate(zip(left, right)):
            target = (mesh.vertices[a[index]] + mesh.vertices[b[index]]) / 2
            va.co = tuple(target)
            bmesh.ops.weld_verts(bm, targetmap={vb: va})
            if not va.is_valid:
                raise ValueError("Stitch did not preserve a unique target vertex")
            overrides[hash(va)] = target
        vertices, faces = _export(bm, origin, mesh, overrides)
        if len(vertices) != len(mesh.vertices) - len(a):
            raise ValueError(
                "Stitch merged more vertices than its explicit one-to-one mapping"
            )
        result = _finish(
            mesh,
            vertices,
            faces,
            "stitch_boundaries",
            {
                "loop_size": len(a),
                "twist_offset": parameters.get("twist_offset", 0),
                "max_pair_distance": float(distances.max()),
                "placement": "pair_midpoints",
                "one_to_one_mapping": True,
            },
        )
        return _check_surface(mesh, result, preserve_faces=True)
    finally:
        bm.free()


def _fill_patch(mesh, parameters):
    bmesh = _runtime()
    loop, sign = _boundary_loop(mesh, parameters.get("loop"), "loop")
    iterations = parameters.get("fair_iterations", 0)
    if type(iterations) is not int or not 0 <= iterations <= 20:
        raise ValueError("fair_iterations must be an integer in [0,20]")
    bm, origin = _build(mesh)
    try:
        bm.verts.ensure_lookup_table()
        order = loop[::-1] if sign > 0 else loop
        # Operators can invalidate Python BMVert wrappers while retaining the
        # native vertices. Their pointer-based hash stays stable; wrapper set
        # membership does not, so never use it to choose protected old vertices.
        old_vertices = {hash(v) for v in bm.verts}
        old_edges = {hash(e) for e in bm.edges}
        try:
            patch = bm.faces.new([bm.verts[index] for index in order])
        except ValueError as exc:
            raise ValueError("Patch would duplicate an existing face") from exc
        new_faces = bmesh.ops.triangulate(bm, faces=[patch])["faces"]
        if iterations:
            internal = [edge for edge in bm.edges if hash(edge) not in old_edges]
            if internal:
                bmesh.ops.subdivide_edges(
                    bm, edges=internal, cuts=1, use_grid_fill=False
                )
            elif new_faces:
                bmesh.ops.poke(bm, faces=new_faces, offset=0)
            interior = [v for v in bm.verts if hash(v) not in old_vertices]
            for _ in range(iterations):
                if interior:
                    bmesh.ops.smooth_vert(
                        bm,
                        verts=interior,
                        factor=0.5,
                        use_axis_x=True,
                        use_axis_y=True,
                        use_axis_z=True,
                    )
        else:
            interior = []
        vertices, faces = _export(bm, origin, mesh)
        result = _finish(
            mesh,
            vertices,
            faces,
            "fill_patch",
            {
                "boundary_vertices": len(loop),
                "created_triangles": len(faces) - len(mesh.faces),
                "fair_iterations": iterations,
                "fair_interior_vertices": len(interior),
                "limitation": "Triangulated boundary patch with bounded interior umbrella fairing, not curvature reconstruction.",
            },
        )
        return _check_surface(mesh, result)
    finally:
        bm.free()


def execute(mesh, operation, parameters=None):
    """Execute a validated surgery action on an independent mesh copy."""
    if not isinstance(mesh, MeshData):
        raise TypeError("mesh must be MeshData")
    mesh = MeshData(mesh.vertices, mesh.faces, mesh.metadata)
    if len(mesh.vertices) > _LIMIT or len(mesh.faces) > _LIMIT:
        raise ValueError("Surgery input exceeds 8 million elements")
    if operation not in ACTIONS:
        raise ValueError(f"Unsupported surgery action: {operation!r}")
    if parameters is None:
        parameters = {}
    if not isinstance(parameters, dict):
        raise ValueError("Surgery parameters must be an object")
    extra = set(parameters) - _ALLOWED[operation]
    if extra:
        raise ValueError(f"Unsupported {operation} parameters: {sorted(extra)}")
    _runtime()
    return globals()["_" + operation](mesh, parameters)
