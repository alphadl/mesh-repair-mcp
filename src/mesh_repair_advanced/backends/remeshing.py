"""Bounded local refinement, reference projection and sampled wall correction.

These array-only tools require Blender Python. ``remesh_region`` performs adaptive
edge subdivision and constrained smoothing. An optional bounded pass coarsens
and improves planar interior patches through legal edge collapses and flips. Thin-wall correction is deliberately restricted to
parallel opposite face-centroid probes on one closed outward-oriented component.
"""

from __future__ import annotations

import json
import importlib
import math
from pathlib import Path
import zipfile

import numpy as np

from ..models import MeshData, BackendUnavailable
from ..localization import resolve_region

ACTIONS = ("remesh_region", "project_to_reference", "repair_thin_walls")
MAX_VERTICES = 500_000
MAX_FACES = 1_000_000
MAX_REFERENCE_BYTES = 256 * 1024 * 1024


def _runtime():
    try:
        return importlib.import_module("bpy"), importlib.import_module("bmesh")
    except ImportError as exc:
        raise BackendUnavailable(
            "Local refinement/projection requires Blender Python (bpy)."
        ) from exc


def _bmesh(mesh):
    _, bmesh = _runtime()
    bm = bmesh.new()
    try:
        for vertex in mesh.vertices:
            bm.verts.new(tuple(vertex))
        bm.verts.ensure_lookup_table()
        for face in mesh.faces:
            bm.faces.new([bm.verts[int(i)] for i in face])
        bm.verts.index_update()
        bm.faces.index_update()
        return bm
    except Exception:
        bm.free()
        raise ValueError(
            "Local refinement requires valid unique nondegenerate triangles; clean first"
        )


def _intersection_pairs(vertices, faces):
    tree = _tree(vertices, faces)
    return [
        (a, b)
        for a, b in tree.overlap(tree)
        if a < b and not set(faces[a]).intersection(faces[b])
    ]


def _number(params, name, default=None, *, positive=True, upper=None):
    value = params.get(name, default)
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
        or (value <= 0 if positive else value < 0)
        or (upper is not None and value > upper)
    ):
        raise ValueError(
            f"{name} must be a finite {'positive' if positive else 'non-negative'} number"
            + (f" <= {upper}" if upper else "")
        )
    return float(value)


def _boolean(params, name, default):
    value = params.get(name, default)
    if type(value) is not bool:
        raise ValueError(f"{name} must be boolean")
    return value


def _validate(mesh, operation, parameters):
    if operation not in ACTIONS:
        raise ValueError(f"unsupported remeshing operation: {operation}")
    if not isinstance(mesh, MeshData):
        raise TypeError("mesh must be MeshData")
    mesh = MeshData(mesh.vertices, mesh.faces, mesh.metadata)
    if len(mesh.vertices) > MAX_VERTICES or len(mesh.faces) > MAX_FACES:
        raise ValueError(
            "local operator input exceeds 500000 vertices / 1000000 triangles"
        )
    if not isinstance(parameters, dict):
        raise ValueError("parameters must be an object")
    allowed = {
        "remesh_region": {
            "region",
            "target_edge_length",
            "iterations",
            "preserve_boundary",
            "preserve_sharp_angle",
            "max_edge_edits",
            "project",
        },
        "project_to_reference": {"region", "reference_path", "max_distance", "blend"},
        "repair_thin_walls": {"region", "min_thickness", "max_displacement"},
    }[operation]
    if set(parameters) - allowed:
        raise ValueError(f"unsupported parameters: {sorted(set(parameters) - allowed)}")
    if "region" not in parameters:
        raise ValueError("region is required; select an explicit snapshot region")
    region = resolve_region(mesh, parameters["region"])
    return mesh, region


def _tree(vertices, faces):
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree

    return BVHTree.FromPolygons(
        [Vector(tuple(v)) for v in vertices],
        faces.tolist(),
        all_triangles=True,
        epsilon=0,
    )


def _output(source, vertices, faces, operation, details, preserved):
    result = MeshData(vertices, faces, source.metadata)
    result.metadata["topology_preserved"] = bool(preserved)
    result.metadata["blender_operation"] = {"name": operation, **details}
    return result


def _reference(path_value):
    if not isinstance(path_value, str) or not Path(path_value).is_absolute():
        raise ValueError("reference_path must be an absolute local NPZ path")
    path = Path(path_value)
    if path.suffix.lower() != ".npz" or not path.is_file():
        raise ValueError("reference_path must identify an existing .npz geometry file")
    if path.stat().st_size > MAX_REFERENCE_BYTES:
        raise ValueError("reference NPZ exceeds 256 MiB compressed-size limit")
    try:
        with zipfile.ZipFile(path) as archive:
            entries = archive.infolist()
            if sum(info.file_size for info in entries) > MAX_REFERENCE_BYTES:
                raise ValueError(
                    "reference NPZ exceeds 256 MiB uncompressed-size limit"
                )
            if len({info.filename for info in entries}) != len(entries):
                raise ValueError("reference NPZ contains duplicate member names")
            # A tiny NPY file can declare an enormous array in its header. Check
            # headers before np.load can allocate according to those claims.
            for name, cap in (
                ("vertices", MAX_VERTICES),
                ("faces", MAX_FACES),
                ("metadata_json", 1),
            ):
                member = name + ".npy"
                if member not in archive.namelist():
                    if name == "metadata_json":
                        continue
                    raise ValueError("reference NPZ requires vertices and faces")
                with archive.open(member) as stream:
                    version = np.lib.format.read_magic(stream)
                    if version == (1, 0):
                        shape, _, dtype = np.lib.format.read_array_header_1_0(stream)
                    elif version == (2, 0):
                        shape, _, dtype = np.lib.format.read_array_header_2_0(stream)
                    else:
                        raise ValueError("unsupported reference NPY header version")
                    if dtype.hasobject:
                        raise ValueError(
                            "pickled object arrays are forbidden in geometry references"
                        )
                    if name != "metadata_json" and (
                        len(shape) != 2 or shape[1] != 3 or not 1 <= shape[0] <= cap
                    ):
                        raise ValueError(
                            "reference NPY shape exceeds geometry resource limits"
                        )
                    if name == "metadata_json" and (
                        shape != () or dtype.itemsize > 1024 * 1024
                    ):
                        raise ValueError(
                            "reference metadata must be a scalar string below 1 MiB"
                        )
                    expected = math.prod(shape) * dtype.itemsize
                    if (
                        expected > MAX_REFERENCE_BYTES
                        or stream.tell() + expected > archive.getinfo(member).file_size
                    ):
                        raise ValueError(
                            "reference NPY header exceeds available bounded data"
                        )
        with np.load(path, allow_pickle=False) as data:
            metadata = (
                json.loads(str(data["metadata_json"].item()))
                if "metadata_json" in data
                else {}
            )
            reference = MeshData(data["vertices"], data["faces"], metadata)
    except (OSError, KeyError, EOFError, zipfile.BadZipFile, TypeError) as exc:
        raise ValueError(f"invalid geometry reference NPZ: {exc}") from exc
    if len(reference.vertices) > MAX_VERTICES or len(reference.faces) > MAX_FACES:
        raise ValueError("reference exceeds 500000 vertices / 1000000 triangles")
    from .numpy_backend import _valid_faces

    if not _valid_faces(reference).all():
        raise ValueError(
            "reference has degenerate triangles; clean the reference first"
        )
    return reference


def _project(mesh, region, parameters):
    reference = _reference(parameters.get("reference_path"))
    maximum = _number(parameters, "max_distance")
    blend = _number(parameters, "blend", 1.0, upper=1.0)
    for key in ("coordinate_space", "units"):
        if (
            key in reference.metadata
            and key in mesh.metadata
            and reference.metadata[key] != mesh.metadata[key]
        ):
            raise ValueError(
                f"input and reference {key} differ; align them explicitly first"
            )
    tree = _tree(reference.vertices, reference.faces)
    vertices = mesh.vertices.copy()
    distances = []
    for index in region["vertex_indices"]:
        nearest, _, face_index, distance = tree.find_nearest(
            tuple(mesh.vertices[index])
        )
        if nearest is None or face_index is None or not math.isfinite(distance):
            raise ValueError(
                "reference projection could not find a finite surface point"
            )
        if distance > maximum:
            raise ValueError(
                f"projection distance {distance:.9g} exceeds max_distance; no vertices changed"
            )
        vertices[index] += blend * (np.asarray(nearest) - vertices[index])
        distances.append(float(distance))
    return _output(
        mesh,
        vertices,
        mesh.faces,
        "project_to_reference",
        {
            "method": "nearest_point_on_reference_triangles",
            "reference_fingerprint": reference.fingerprint(),
            "reference_path": str(Path(parameters["reference_path"]).resolve()),
            "selected_vertices": len(distances),
            "max_projection_distance": max(distances, default=0),
            "blend": blend,
            "outside_region_frozen": True,
            "limitations": [
                "Reference and input must already share coordinate space and units.",
                "Nearest-surface projection does not infer semantic correspondence or repair topology.",
            ],
        },
        True,
    )


def _planar_patch(vertices, before, after):
    """Check wound, nondegenerate triangles on the same planar footprint."""
    old, new = vertices[before], vertices[after]
    old_normals = np.cross(old[:, 1] - old[:, 0], old[:, 2] - old[:, 0])
    new_normals = np.cross(new[:, 1] - new[:, 0], new[:, 2] - new[:, 0])
    size = np.linalg.norm(np.ptp(old.reshape(-1, 3), axis=0))
    if not size:
        return False
    unit = old_normals[0]
    norm = np.linalg.norm(unit)
    if norm <= size**2 * 1e-12:
        return False
    unit = unit / norm
    distances = (old - old[0, 0]) @ unit
    if np.abs(distances).max() > size * 1e-10:
        return False
    old_areas, new_areas = old_normals @ unit, new_normals @ unit
    return bool(
        np.all(old_areas > size**2 * 1e-12)
        and np.all(new_areas > size**2 * 1e-12)
        and abs(old_areas.sum() - new_areas.sum()) <= old_areas.sum() * 1e-10
    )


def _triangle_quality(vertices, faces):
    triangles = vertices[faces]
    edges = triangles[:, [1, 2, 0]] - triangles
    double_area = np.linalg.norm(np.cross(edges[:, 0], -edges[:, 2]), axis=1)
    return float(
        np.min(2 * math.sqrt(3) * double_area / np.sum(edges * edges, axis=(1, 2)))
    )


def _quality_edits(
    bm, vertices, faces, allowed, frozen, layer, target, budget, sharp_angle
):
    """Edit disjoint planar patches, validating the original link and oriented area."""
    bm.normal_update()
    bm.faces.index_update()
    bm.verts.index_update()
    bm.verts.ensure_lookup_table()
    # This optional stage always protects boundaries, features and the selection rim.
    movable = {
        v.index
        for v in bm.verts
        if v.index in allowed
        and v.index not in frozen
        and v.is_manifold
        and all(f[layer] for f in v.link_faces)
        and all(
            e.is_manifold and e.is_contiguous and e.calc_face_angle(0.0) < sharp_angle
            for e in v.link_edges
        )
    }
    edges = []
    for edge in bm.edges:
        a, b = sorted(v.index for v in edge.verts)
        if a in movable and b in movable and edge.is_manifold:
            length = float(np.linalg.norm(vertices[a] - vertices[b]))
            edges.append((length, a, b))
    edges.sort()
    output = faces.copy()
    face_keep = np.ones(len(faces), dtype=bool)
    removed = []
    reserved = set()
    edits = []
    checks = 0
    check_limit = max(64, min(4096, budget * 32))

    for kind in ("collapse", "flip"):
        for length, a, b in edges if kind == "collapse" else reversed(edges):
            if len(edits) == budget or checks >= check_limit:
                break
            if kind == "collapse" and length >= target * 0.65:
                break
            if a in reserved or b in reserved:
                continue
            checks += 1
            va, vb = bm.verts[a], bm.verts[b]
            edge = bm.edges.get((va, vb))
            pair = [f.index for f in edge.link_faces]
            opposite = [next(int(v) for v in faces[f] if v not in (a, b)) for f in pair]
            c, d = opposite
            if c == d:
                continue
            if kind == "collapse":
                # Keep one original endpoint. The closed one-ring of the removed
                # vertex is replaced with an oriented fan with identical boundary.
                patch = [f.index for f in vb.link_faces]
                if len(patch) > 64:
                    continue
                touched = set(map(int, faces[patch].ravel()))
                if touched & reserved:
                    continue
                neighbors_a = {e.other_vert(va).index for e in va.link_edges}
                neighbors_b = {e.other_vert(vb).index for e in vb.link_edges}
                if neighbors_a & neighbors_b != {c, d}:
                    continue
                kept = [f for f in patch if f not in pair]
                changed = faces[kept].copy()
                changed[changed == b] = a
                # The tetrahedron satisfies the vertex-only link condition, but
                # contracting it can duplicate a face in the retained one-ring.
                existing = {
                    tuple(sorted(faces[f.index]))
                    for f in va.link_faces
                    if f.index not in pair
                }
                keys = {tuple(sorted(f)) for f in changed}
                if not len(changed) or len(keys) != len(changed) or keys & existing:
                    continue
                if not _planar_patch(vertices, faces[patch], changed):
                    continue
                output[kept] = changed
                face_keep[pair] = False
                removed.append(b)
                edits.append({"kind": kind, "edge": [a, b], "retained_vertex": a})
            else:
                touched = {a, b, c, d}
                if (
                    not touched <= movable
                    or touched & reserved
                    or bm.edges.get((bm.verts[c], bm.verts[d]))
                ):
                    continue
                # Pair the new faces with the oriented boundary of the old pair.
                first = faces[pair[0]].tolist()
                if first[(first.index(a) + 1) % 3] != b:
                    a, b = b, a
                changed = np.array([[c, a, d], [c, d, b]])
                old = faces[pair]
                if not _planar_patch(vertices, old, changed):
                    continue
                q0, q1 = (
                    _triangle_quality(vertices, old),
                    _triangle_quality(vertices, changed),
                )
                if q1 <= q0 + 1e-8:
                    continue
                output[pair] = changed
                edits.append(
                    {
                        "kind": kind,
                        "edge": [a, b],
                        "opposite_edge": [c, d],
                        "minimum_quality_before": q0,
                        "minimum_quality_after": q1,
                    }
                )
            reserved.update(touched)

    # Preserve the order of every surviving vertex. The list of removed IDs
    # lets callers reconstruct the compact output mapping without a dense table.
    keep = np.ones(len(vertices), dtype=bool)
    keep[removed] = False
    compact = np.cumsum(keep) - 1
    details = {
        "edits": edits,
        "candidate_checks": checks,
        "max_candidate_checks": check_limit,
        "max_edge_edits": budget,
        "removed_vertex_indices_before_compaction": sorted(removed),
    }
    return vertices[keep], compact[output[face_keep]], details


def _refine(mesh, region, parameters):
    _, bmesh = _runtime()
    target = _number(parameters, "target_edge_length")
    edge_budget = parameters.get("max_edge_edits", 0)
    if type(edge_budget) is not int or not 0 <= edge_budget <= 128:
        raise ValueError("max_edge_edits must be an integer in [0,128]")
    iterations = parameters.get("iterations", 1)
    if type(iterations) is not int or not 1 <= iterations <= 5:
        raise ValueError("iterations must be an integer in [1,5]")
    preserve_boundary = _boolean(parameters, "preserve_boundary", True)
    project = _boolean(parameters, "project", True)
    sharp_angle = math.radians(
        _number(parameters, "preserve_sharp_angle", 45.0, upper=180.0)
    )
    from .numpy_backend import _valid_faces

    if not _valid_faces(mesh).all():
        raise ValueError("clean degenerate triangles before local refinement")
    selected = set(region["vertex_indices"])
    selected_faces = {
        i
        for i in region["face_indices"]
        if all(int(v) in selected for v in mesh.faces[i])
    }
    if not selected_faces:
        raise ValueError("region must contain at least one complete triangle")
    reference = _tree(mesh.vertices, mesh.faces) if project else None
    bm = _bmesh(mesh)
    try:
        bm.verts.ensure_lookup_table()
        bm.faces.ensure_lookup_table()
        bm.normal_update()
        bm.verts.index_update()
        allowed = set(selected)
        layer = bm.faces.layers.int.new("__repair_region")
        for index, face in enumerate(bm.faces):
            face[layer] = int(index in selected_faces)
        frozen = set(range(len(mesh.vertices))) - allowed
        for edge in bm.edges:
            incident = list(edge.link_faces)
            region_rim = any(face[layer] for face in incident) and any(
                not face[layer] for face in incident
            )
            feature = edge.is_manifold and edge.calc_face_angle(0.0) >= sharp_angle
            if (
                region_rim
                or feature
                or (preserve_boundary and edge.is_boundary)
                or len(incident) > 2
            ):
                frozen.update(v.index for v in edge.verts)
        frozen_original = set(frozen)
        rounds = []
        created = 0
        for round_index in range(iterations):
            bm.normal_update()
            eligible = [
                edge
                for edge in bm.edges
                if all(v.index in allowed and v.index not in frozen for v in edge.verts)
                and edge.link_faces
                and all(face[layer] for face in edge.link_faces)
            ]
            long_edges = [
                edge for edge in eligible if edge.calc_length() > target * (1 + 1e-7)
            ]
            if (
                len(bm.verts) + len(long_edges) > MAX_VERTICES
                or len(bm.faces) + 6 * len(long_edges) > MAX_FACES
            ):
                raise ValueError(
                    "adaptive subdivision would exceed local vertex/face resource budget"
                )
            if long_edges:
                count_before = len(bm.verts)
                positions_before = np.asarray([v.co[:] for v in bm.verts])
                bmesh.ops.subdivide_edges(
                    bm, edges=long_edges, cuts=1, use_grid_fill=True
                )
                # Subdivision may invalidate every Python BMVert wrapper when
                # it adds internal custom layers. Reacquire by stable insertion
                # order and verify no existing vertex was replaced or moved.
                bm.verts.index_update()
                positions_after = np.asarray([v.co[:] for v in bm.verts])
                if len(positions_after) < count_before or not np.array_equal(
                    positions_after[:count_before], positions_before
                ):
                    raise ValueError(
                        "subdivision did not preserve existing vertex mapping; candidate rejected"
                    )
                allowed.update(range(count_before, len(bm.verts)))
                created += len(bm.verts) - count_before
            # Smooth only interior non-feature vertices. Re-freeze any sharp or
            # open-boundary edges introduced during refinement.
            bm.normal_update()
            for edge in bm.edges:
                if (preserve_boundary and edge.is_boundary) or (
                    edge.is_manifold and edge.calc_face_angle(0.0) >= sharp_angle
                ):
                    frozen.update(v.index for v in edge.verts)
            moving = [
                v for v in bm.verts if v.index in allowed and v.index not in frozen
            ]
            new_positions = {}
            for vertex in moving:
                neighbors = [edge.other_vert(vertex) for edge in vertex.link_edges]
                if not neighbors:
                    continue
                average = sum((v.co for v in neighbors), vertex.co * 0) / len(neighbors)
                proposed = vertex.co.lerp(average, 0.2)
                if reference is not None:
                    nearest, _, _, _ = reference.find_nearest(proposed)
                    if nearest is None:
                        raise ValueError(
                            "reference projection failed during local refinement"
                        )
                    proposed = nearest
                new_positions[vertex] = proposed
            for vertex, point in new_positions.items():
                vertex.co = point
            rounds.append(
                {
                    "iteration": round_index + 1,
                    "subdivided_edges": len(long_edges),
                    "smoothed_vertices": len(new_positions),
                }
            )
        bmesh.ops.triangulate(
            bm, faces=[face for face in bm.faces if len(face.verts) != 3]
        )
        ordered = list(bm.verts)
        index_map = {v: i for i, v in enumerate(ordered)}
        vertices = np.asarray([v.co[:] for v in ordered], dtype=np.float64)
        faces = np.asarray(
            [[index_map[v] for v in face.verts] for face in bm.faces], dtype=np.int64
        )
        if len(vertices) > MAX_VERTICES or len(faces) > MAX_FACES:
            raise ValueError("triangulated refinement exceeds local resource budget")
        # BMesh uses float32. Restore all frozen input coordinates bit-for-bit,
        # including input vertices outside the region and original sharp features.
        if frozen_original:
            ids = sorted(frozen_original)
            vertices[ids] = mesh.vertices[ids]
        outside = sorted(set(range(len(mesh.vertices))) - selected)
        if outside:
            vertices[outside] = mesh.vertices[outside]
        canonical = {tuple(sorted(map(int, face))) for face in faces}
        if any(
            tuple(sorted(map(int, mesh.faces[i]))) not in canonical
            for i in range(len(mesh.faces))
            if i not in selected_faces
        ):
            raise ValueError(
                "refinement changed a face outside the explicit region; candidate rejected"
            )
        preserved = len(vertices) == len(mesh.vertices) and np.array_equal(
            faces, mesh.faces
        )
        if not any(
            item["subdivided_edges"] or item["smoothed_vertices"] for item in rounds
        ):
            vertices, faces, preserved = mesh.vertices, mesh.faces, True
        edge_details = {}
        if edge_budget:
            vertices, faces, edits = _quality_edits(
                bm,
                vertices,
                faces,
                allowed,
                frozen,
                layer,
                target,
                edge_budget,
                sharp_angle,
            )
            edge_details["planar_edge_edits"] = edits
            if edits["edits"]:
                preserved = False
        return _output(
            mesh,
            vertices,
            faces,
            "remesh_region",
            {
                "method": (
                    "adaptive_subdivision_smoothing_with_planar_edge_edits"
                    if edge_budget
                    else "adaptive_edge_subdivision_constrained_smoothing"
                ),
                **edge_details,
                "full_isotropic_remeshing": False,
                "target_edge_length": target,
                "iterations": rounds,
                "created_vertices": created,
                "frozen_input_vertices": len(frozen_original),
                "outside_region_frozen": True,
                "preserve_boundary": preserve_boundary,
                "preserve_sharp_angle": math.degrees(sharp_angle),
                "project_to_initial_surface": project,
                "reference_fingerprint": mesh.fingerprint(),
                "limitations": [
                    "The target length guides refinement. Optional edge edits operate only on planar manifold interior patches and do not guarantee uniform tessellation.",
                    "Feature and region-boundary freezing can prevent refinement of a small or fully constrained region.",
                    "Topology changes require explicit attribute-loss handling at scene writeback.",
                ],
            },
            preserved,
        )
    finally:
        bm.free()


def _normals(vertices, faces):
    normal = np.cross(
        vertices[faces[:, 1]] - vertices[faces[:, 0]],
        vertices[faces[:, 2]] - vertices[faces[:, 0]],
    )
    length = np.linalg.norm(normal, axis=1)
    if np.any(length <= np.finfo(float).eps):
        raise ValueError("thin-wall correction does not support degenerate triangles")
    return normal / length[:, None]


def _thickness_probes(
    vertices, faces, face_indices, reference_normals, epsilon, maximum
):
    from mathutils import Vector

    tree = _tree(vertices, faces)
    records = []
    parallel_limit = -math.cos(math.radians(15))
    for index in face_indices:
        center = vertices[faces[index]].mean(axis=0)
        normal = reference_normals[index]
        origin = center - epsilon * normal
        point, _, opposite, distance = tree.ray_cast(
            Vector(tuple(origin)), Vector(tuple(-normal)), maximum
        )
        if point is None or opposite is None or opposite == index:
            raise ValueError(
                "selected face has no reliable opposite interior wall ray; unsupported thickness geometry"
            )
        if reference_normals[opposite].dot(normal) > parallel_limit:
            raise ValueError(
                "opposing wall is not parallel within 15 degrees; bounded slab correction is unsupported here"
            )
        records.append((index, opposite, float(distance + epsilon)))
    return records


def _thin_walls(mesh, region, parameters):
    from .numpy_backend import NumpyBackend

    target = _number(parameters, "min_thickness")
    budget = _number(parameters, "max_displacement")
    diagnostics = NumpyBackend().inspect_topology(mesh)
    if (
        not diagnostics["is_manifold"]
        or not diagnostics["is_closed"]
        or not diagnostics["winding_consistent"]
        or diagnostics["num_components"] != 1
        or diagnostics.get("signed_volume") is None
        or diagnostics["signed_volume"] <= 0
    ):
        raise ValueError(
            "thin-wall correction supports one closed, manifold, consistently outward-oriented solid; open sheets require solidify"
        )
    if _intersection_pairs(mesh.vertices, mesh.faces):
        raise ValueError(
            "resolve detected self-intersections before thin-wall correction"
        )
    selected = set(region["vertex_indices"])
    face_indices = [
        i
        for i in region["face_indices"]
        if all(int(v) in selected for v in mesh.faces[i])
    ]
    if not face_indices:
        raise ValueError("thin-wall region must contain at least one complete triangle")
    if len(face_indices) > 20_000:
        raise ValueError(
            "thin-wall correction is limited to 20000 selected face-centroid probes"
        )
    reference_normals = _normals(mesh.vertices, mesh.faces)
    diagonal = float(np.linalg.norm(np.ptp(mesh.vertices, axis=0)))
    epsilon = max(diagonal * 1e-7, np.finfo(float).eps * 100)
    if target <= epsilon * 100:
        raise ValueError(
            "min_thickness is below reliable ray precision at this mesh scale"
        )
    vertices = mesh.vertices.copy()
    rounds = []
    selected_faces = set(face_indices)
    before = None
    tolerance = max(target * 1e-5, epsilon * 4)
    for round_index in range(4):
        probes = _thickness_probes(
            vertices,
            mesh.faces,
            face_indices,
            reference_normals,
            epsilon,
            diagonal + budget * 4,
        )
        minimum = min(record[2] for record in probes)
        if before is None:
            before = minimum
        rounds.append(
            {
                "round": round_index,
                "minimum_sampled_thickness": minimum,
                "below_target_probes": sum(
                    distance < target - tolerance for _, _, distance in probes
                ),
            }
        )
        if minimum >= target - tolerance:
            break
        if round_index == 3:
            raise ValueError(
                "bounded thickness correction did not satisfy all selected probes; no candidate returned"
            )
        proposals = [[] for _ in vertices]
        for index, opposite, distance in probes:
            if distance >= target - tolerance:
                continue
            # Two selected opposing faces each move half the deficit. A selected
            # face opposite an unselected wall carries the full deficit itself.
            amount = (target - distance) * (0.5 if opposite in selected_faces else 1.0)
            delta = reference_normals[index] * amount * 1.00001
            for vertex in mesh.faces[index]:
                proposals[int(vertex)].append(delta)
        candidate = vertices.copy()
        for index in selected:
            if not proposals[index]:
                continue
            values = np.asarray(proposals[index])
            direction = values.mean(axis=0)
            if np.linalg.norm(direction) < 0.25 * np.linalg.norm(values, axis=1).max():
                raise ValueError(
                    "conflicting wall-normal corrections at selected vertices; unsupported geometry"
                )
            # Triangle count should not dilute a larger same-direction deficit.
            magnitude = np.linalg.norm(values, axis=1).max()
            candidate[index] += direction / np.linalg.norm(direction) * magnitude
        if np.linalg.norm(candidate - mesh.vertices, axis=1).max() > budget * (
            1 + 1e-7
        ):
            raise ValueError(
                "required thin-wall offset exceeds max_displacement; no candidate returned"
            )
        vertices = candidate
    candidate_normals = _normals(vertices, mesh.faces)
    if np.any(np.einsum("ij,ij->i", candidate_normals, reference_normals) <= 0.2):
        raise ValueError(
            "wall correction rotates or inverts reference surface normals; no candidate returned"
        )
    if _intersection_pairs(vertices, mesh.faces):
        raise ValueError(
            "wall correction introduced BVH intersection candidates; no candidate returned"
        )
    return _output(
        mesh,
        vertices,
        mesh.faces,
        "repair_thin_walls",
        {
            "method": "bounded_parallel_opposite_face_centroid_normal_offsets",
            "reference_fingerprint": mesh.fingerprint(),
            "selected_face_probes": len(face_indices),
            "min_thickness": target,
            "minimum_sampled_thickness_before": before,
            "minimum_sampled_thickness_after": rounds[-1]["minimum_sampled_thickness"],
            "max_actual_displacement": float(
                np.linalg.norm(vertices - mesh.vertices, axis=1).max()
            ),
            "outside_region_frozen": True,
            "normal_reference": "initial_input_face_normals",
            "rounds": rounds,
            "limitations": [
                "Face-centroid ray sampling does not certify global minimum wall thickness.",
                "Only a single closed outward-oriented solid with locally parallel opposite walls is supported.",
                "Sharp intersections, open sheets and ambiguous rays are refused; use solidify or an explicit modeling operation.",
            ],
        },
        True,
    )


def execute(mesh: MeshData, operation: str, parameters: dict) -> MeshData:
    """Execute on array copies, with strict input/parameter/resource validation."""
    mesh, region = _validate(mesh, operation, parameters)
    _runtime()
    if operation == "project_to_reference":
        return _project(mesh, region, parameters)
    if operation == "remesh_region":
        return _refine(mesh, region, parameters)
    return _thin_walls(mesh, region, parameters)
