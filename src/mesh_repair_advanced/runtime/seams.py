"""Explicit normalization of import-time exact-position seams.

A glTF can split one surface into disconnected patches to carry corner UVs and
normals as indexed vertices. This helper welds exact positions on a mesh copy,
then restores authored corner data. It is not a general near-vertex weld and
never deletes faces, touches the source asset file, or edits other mesh users.
"""

from __future__ import annotations

from collections import defaultdict
import uuid

import numpy as np


def _position(value):
    return tuple(float(x) for x in value)


def _edge_key(a, b):
    return tuple(sorted((a, b)))


def _value(element, field):
    value = getattr(element, field)
    if isinstance(value, (bool, int, float, str, bytes)):
        return value
    try:
        return tuple(value)
    except TypeError as exc:
        raise ValueError(
            f"Unsupported attribute value type: {type(value).__name__}"
        ) from exc


def _attribute_field(attribute):
    if not len(attribute.data):
        return "value"
    for name in ("value", "vector", "color"):
        if hasattr(attribute.data[0], name):
            return name
    raise ValueError(
        f"Cannot preserve attribute {attribute.name!r} of type {attribute.data_type}"
    )


def _equal(a, b):
    try:
        return bool(np.array_equal(a, b))
    except Exception:
        return a == b


def _stats(data):
    from ..models import MeshData
    from ..backends.numpy_backend import NumpyBackend

    data.calc_loop_triangles()
    vertices = np.asarray([v.co[:] for v in data.vertices], dtype=np.float64)
    faces = np.asarray([t.vertices[:] for t in data.loop_triangles], dtype=np.int64)
    report = NumpyBackend().inspect_topology(MeshData(vertices, faces))
    return {
        key: report[key]
        for key in (
            "num_vertices",
            "num_faces",
            "num_components",
            "boundary_edges",
            "non_manifold_edges",
            "non_manifold_vertices",
            "is_manifold",
            "is_closed",
            "winding_consistent",
        )
    }


def normalize_object_seams(obj):
    """Exact-weld an imported mesh object after explicit caller authorization.

    Changes ``obj.data`` only after every check passes. Other users of its
    original mesh keep that mesh. Retains polygon count, loop UVs, material
    indices, smooth flags, supported custom point/face/corner/edge attributes,
    and actual corner normal vectors. Conflicting merged point/edge attributes,
    rigged/shape-key inputs, removed faces and ambiguous face mappings reject
    transactionally rather than silently discard data. Coordinates remain local.
    """
    import bpy, bmesh

    if obj is None or obj.type != "MESH" or obj.mode != "OBJECT":
        raise ValueError("Seam normalization requires a mesh object in Object Mode")
    source = obj.data
    if source.shape_keys is not None or len(obj.vertex_groups):
        raise ValueError(
            "Normalize seams before adding shape keys or vertex groups; their merge correspondence is not supported"
        )
    if not len(source.polygons):
        raise ValueError("Object has no surface faces")
    positions = [_position(v.co) for v in source.vertices]
    aliases = defaultdict(list)
    for index, position in enumerate(positions):
        aliases[position].append(index)
    before = _stats(source)
    if len(aliases) == len(positions):
        return {
            "normalized": False,
            "reason": "no_exact_position_seams",
            "before": before,
            "after": dict(before),
            "removed_vertices": 0,
            "preserved_uv_layers": list(source.uv_layers.keys()),
            "preserved_material_slots": len(source.materials),
            "corner_normals_preserved": True,
        }
    if len(source.vertices) > 8_000_000 or len(source.polygons) > 8_000_000:
        raise ValueError("Seam normalization exceeds the mesh resource budget")
    corner_normals = [_position(n.vector) for n in source.corner_normals]
    source_had_custom_normals = bool(source.has_custom_normals)
    face_loops = []
    for polygon in source.polygons:
        mapping = {}
        for loop_index in polygon.loop_indices:
            position = positions[source.loops[loop_index].vertex_index]
            if position in mapping:
                raise ValueError(
                    "A polygon contains repeated exact positions; welding would make its face mapping ambiguous"
                )
            mapping[position] = loop_index
        face_loops.append(mapping)
    edge_aliases = defaultdict(list)
    for edge in source.edges:
        edge_aliases[
            _edge_key(positions[edge.vertices[0]], positions[edge.vertices[1]])
        ].append(edge.index)
    attributes = []
    for attribute in source.attributes:
        # Selection/internal topology attributes are derived. Encoded custom
        # normals and sharp edges are restored from actual corner normal vectors.
        if attribute.name.startswith(".") or attribute.name in (
            "position",
            "custom_normal",
            "sharp_edge",
        ):
            continue
        if attribute.domain not in ("POINT", "EDGE", "FACE", "CORNER"):
            raise ValueError(
                f"Unsupported attribute domain: {attribute.name} / {attribute.domain}"
            )
        field = _attribute_field(attribute)
        values = [_value(element, field) for element in attribute.data]
        if attribute.domain in ("POINT", "EDGE"):
            groups = (
                aliases.values()
                if attribute.domain == "POINT"
                else edge_aliases.values()
            )
            for indices in groups:
                first = values[indices[0]]
                if any(not _equal(first, values[index]) for index in indices[1:]):
                    raise ValueError(
                        f"Conflicting merged {attribute.domain.lower()} attribute {attribute.name!r}; seam normalization refused"
                    )
        attributes.append(
            {
                "name": attribute.name,
                "domain": attribute.domain,
                "data_type": attribute.data_type,
                "field": field,
                "values": values,
            }
        )
    material_indices = [int(p.material_index) for p in source.polygons]
    smooth_flags = [bool(p.use_smooth) for p in source.polygons]
    uv_active = source.uv_layers.active_index
    temporary_name = "__repair_source_face_" + uuid.uuid4().hex
    candidate = None
    bm = bmesh.new()
    try:
        bm.from_mesh(source)
        bm.faces.ensure_lookup_table()
        bm.verts.ensure_lookup_table()
        layer = bm.faces.layers.int.new(temporary_name)
        for index, face in enumerate(bm.faces):
            face[layer] = index
        # remove_doubles at radius zero is a no-op in Blender 4.3.
        # The exact-position classes were computed from the original vertices.
        merge = {
            bm.verts[i]: bm.verts[group[0]]
            for group in aliases.values()
            for i in group[1:]
        }
        bmesh.ops.weld_verts(bm, targetmap=merge)
        if len(bm.verts) != len(aliases):
            raise ValueError("Exact seam weld did not merge the expected vertices")
        if len(bm.faces) != len(source.polygons):
            raise ValueError(
                "Exact seam weld would delete or combine faces; source retained"
            )
        if any(
            len(set(_position(v.co) for v in face.verts)) != len(face.verts)
            for face in bm.faces
        ):
            raise ValueError(
                "Exact seam weld would create a degenerate polygon; source retained"
            )
        candidate = source.copy()
        candidate.name = source.name + "_SeamsNormalized"
        bm.to_mesh(candidate)
        candidate.update()
        marker = candidate.attributes.get(temporary_name)
        if marker is None or marker.domain != "FACE":
            raise ValueError("Source face correspondence was not retained")
        face_ids = [int(element.value) for element in marker.data]
        if sorted(face_ids) != list(range(len(source.polygons))):
            raise ValueError("Source face correspondence is incomplete or ambiguous")
        vertex_map = []
        for vertex in candidate.vertices:
            key = _position(vertex.co)
            if key not in aliases:
                raise ValueError("Exact seam weld unexpectedly moved a vertex")
            vertex_map.append(aliases[key][0])
        loop_map = [None] * len(candidate.loops)
        for polygon in candidate.polygons:
            old_face = face_ids[polygon.index]
            if len(polygon.loop_indices) != len(source.polygons[old_face].loop_indices):
                raise ValueError("Exact seam weld changed polygon corner count")
            for loop_index in polygon.loop_indices:
                position = _position(
                    candidate.vertices[candidate.loops[loop_index].vertex_index].co
                )
                if position not in face_loops[old_face]:
                    raise ValueError(
                        "Cannot map a welded corner back to its source face"
                    )
                loop_map[loop_index] = face_loops[old_face][position]
            polygon.material_index = material_indices[old_face]
            polygon.use_smooth = smooth_flags[old_face]
        edge_map = []
        for edge in candidate.edges:
            key = _edge_key(
                _position(candidate.vertices[edge.vertices[0]].co),
                _position(candidate.vertices[edge.vertices[1]].co),
            )
            if key not in edge_aliases:
                raise ValueError("Exact seam weld introduced an unmatched edge")
            edge_map.append(edge_aliases[key][0])
        maps = {
            "POINT": vertex_map,
            "EDGE": edge_map,
            "FACE": face_ids,
            "CORNER": loop_map,
        }
        for captured in attributes:
            attribute = candidate.attributes.get(captured["name"])
            if attribute is None:
                attribute = candidate.attributes.new(
                    captured["name"], captured["data_type"], captured["domain"]
                )
            if (
                attribute.data_type != captured["data_type"]
                or attribute.domain != captured["domain"]
            ):
                raise ValueError(
                    f"Attribute type changed during seam normalization: {captured['name']}"
                )
            values = captured["values"]
            mapping = maps[captured["domain"]]
            if len(attribute.data) != len(mapping):
                raise ValueError("Attribute correspondence length changed")
            for index, old in enumerate(mapping):
                setattr(attribute.data[index], captured["field"], values[old])
        candidate.attributes.remove(marker)
        expected_normals = [corner_normals[index] for index in loop_map]
        candidate.normals_split_custom_set(expected_normals)
        candidate.update()
        observed = np.asarray(
            [normal.vector[:] for normal in candidate.corner_normals], dtype=float
        )
        if observed.shape != (len(expected_normals), 3) or not np.allclose(
            observed, expected_normals, rtol=0, atol=2e-5
        ):
            raise ValueError(
                "Could not preserve authored corner normals through seam normalization"
            )
        if len(candidate.uv_layers) != len(source.uv_layers) or list(
            candidate.uv_layers.keys()
        ) != list(source.uv_layers.keys()):
            raise ValueError("UV layer names/count changed; seam normalization refused")
        if len(candidate.uv_layers):
            candidate.uv_layers.active_index = uv_active
        if list(candidate.materials) != list(source.materials):
            raise ValueError("Material slots changed")
        after = _stats(candidate)
        for key in ("non_manifold_edges", "non_manifold_vertices"):
            if after[key] > before[key]:
                raise ValueError(
                    f"Exact seam welding would introduce {key}; source retained"
                )
        if before["winding_consistent"] and not after["winding_consistent"]:
            raise ValueError(
                "Exact seam welding would introduce inconsistent winding; source retained"
            )
        report = {
            "normalized": True,
            "before": before,
            "after": after,
            "removed_vertices": len(source.vertices) - len(candidate.vertices),
            "preserved_uv_layers": list(candidate.uv_layers.keys()),
            "preserved_material_slots": len(candidate.materials),
            "preserved_attributes": [captured["name"] for captured in attributes],
            "corner_normals_preserved": True,
            "source_had_custom_normals": source_had_custom_normals,
            "introduced_custom_normals": not source_had_custom_normals,
            "attribute_policy": "Conflicting merged point/edge attributes are refused; per-corner UV and normals retained.",
            "scope": "Exact-position import seams only; distinct touching surface parts may require retaining seams.",
        }
        obj.data = candidate
        candidate = None
        return report
    finally:
        bm.free()
        if candidate is not None and candidate.users == 0:
            bpy.data.meshes.remove(candidate)
