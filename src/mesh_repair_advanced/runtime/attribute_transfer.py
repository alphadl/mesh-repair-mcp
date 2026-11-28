"""Copy-only, surface-correspondence attribute migration after retopology.

This transfers sampled authored data, not lost geometric detail. UV islands,
nearby independent surfaces and sharp boundaries can be ambiguous; coverage and
limitations are returned explicitly. Source and target base meshes are untouched.
"""

from __future__ import annotations

import math
import uuid

_CHANNELS = ("uv", "materials", "normals", "vertex_groups", "shape_keys", "colors")
_DEFAULT_CHANNELS = list(_CHANNELS[:4])
_MAX_POINTS = 500_000
_MAX_TRIANGLES = 500_000


def _options(options):
    if options is None:
        options = {}
    if not isinstance(options, dict):
        raise ValueError("options must be an object")
    unknown = set(options) - {
        "channels",
        "max_distance",
        "ambiguity_distance",
        "missing_source",
        "named_layer_mode",
    }
    if unknown:
        raise ValueError(f"Unknown transfer options: {sorted(unknown)}")
    channels = options.get("channels", _DEFAULT_CHANNELS)
    if (
        not isinstance(channels, list)
        or not channels
        or any(not isinstance(c, str) for c in channels)
    ):
        raise ValueError("channels must be a non-empty array of channel names")
    channels = ["uv" if c == "UV" else c for c in channels]
    if len(set(channels)) != len(channels) or set(channels) - set(_CHANNELS):
        raise ValueError(
            "channels must be distinct names from uv, materials, normals, vertex_groups, shape_keys, colors"
        )
    for key in ("max_distance", "ambiguity_distance"):
        value = options.get(key)
        if value is not None and (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
            or value < 0
        ):
            raise ValueError(
                f"{key} must be a finite non-negative world-space distance"
            )
    missing_source = options.get("missing_source", "preserve")
    if missing_source not in ("preserve", "error"):
        raise ValueError("missing_source must be preserve or error")
    named_mode = options.get("named_layer_mode", "legacy")
    if named_mode not in ("legacy", "merge", "replace"):
        raise ValueError("named_layer_mode must be legacy, merge or replace")
    return (
        sorted(channels, key=_CHANNELS.index),
        options.get("max_distance"),
        options.get("ambiguity_distance"),
        missing_source,
        named_mode,
    )


def _object(bpy, value, label):
    obj = bpy.context.scene.objects.get(value) if isinstance(value, str) else value
    if obj is None or obj.type != "MESH" or obj.mode != "OBJECT":
        raise ValueError(
            f"{label} must be a mesh object in Object Mode in the current scene"
        )
    if obj.name not in bpy.context.scene.objects:
        raise ValueError(f"{label} is not in the current scene")
    if not len(obj.data.polygons):
        raise ValueError(f"{label} has no surface polygons")
    if any(not math.isfinite(value) for row in obj.matrix_world for value in row):
        raise ValueError(f"{label} has non-finite world transform values")
    if any(
        not math.isfinite(value) for vertex in obj.data.vertices for value in vertex.co
    ):
        raise ValueError(f"{label} has non-finite coordinates")
    if abs(obj.matrix_world.to_3x3().determinant()) < 1e-30:
        raise ValueError(f"{label} has a singular world transform")
    return obj


def _weights(point, corners):
    a, b, c = corners
    first, second, query = b - a, c - a, point - a
    aa, ab, bb = first.dot(first), first.dot(second), second.dot(second)
    denominator = aa * bb - ab * ab
    if not math.isfinite(denominator) or denominator <= 0:
        raise ValueError(
            "Cannot interpolate a degenerate or numerically unbounded source triangle"
        )
    y = (bb * query.dot(first) - ab * query.dot(second)) / denominator
    z = (aa * query.dot(second) - ab * query.dot(first)) / denominator
    values = [max(0.0, 1.0 - y - z), max(0.0, y), max(0.0, z)]
    total = sum(values)
    result = [v / total for v in values]
    _finite(result, "Barycentric weights")
    return result


def _finite(values, label):
    if any(not math.isfinite(float(value)) for value in values):
        raise ValueError(label + " contains non-finite values")


def _interpolate(values, weights):
    _finite(
        (component for value in values for component in value), "Interpolation source"
    )
    _finite(weights, "Interpolation weights")
    result = sum(
        (value * weight for value, weight in zip(values, weights)), values[0] * 0.0
    )
    _finite(result, "Interpolated attribute")
    return result


def transfer_attributes(source_obj, target_obj, options=None):
    """Migrate selected channels onto a new target copy using world-space triangles.

    options: channels (uv/materials/normals/vertex_groups, optional shape_keys/colors),
    max_distance (world units; default source world AABB diagonal * .05), and
    ambiguity_distance (nearest-distance tie radius; default diagonal * 1e-6).
    Unmatched samples retain target UV/normals/materials when possible; new UVs
    and vertex weights have no source-derived value there and are reported.
    Any hard failure removes the entire candidate transactionally.
    """
    report = {
        "schema_version": "1.0",
        "status": "failed",
        "candidate_object": None,
        "source_object": None,
        "target_object": None,
        "channels": {},
        "mapping": {},
        "warnings": [],
        "not_transferred": [],
    }
    candidate = candidate_data = None
    active_channel = None
    try:
        import bpy
        from mathutils import Vector
        from mathutils.bvhtree import BVHTree

        channels, max_distance, ambiguity, missing_source, named_mode = _options(
            options
        )
        source, target = (
            _object(bpy, source_obj, "source"),
            _object(bpy, target_obj, "target"),
        )
        report.update(source_object=source.name, target_object=target.name)
        if source is target:
            raise ValueError("Source and target must be distinct objects")
        source_data, target_data = source.data, target.data
        if len(source_data.vertices) > _MAX_TRIANGLES * 3:
            raise ValueError("Source exceeds the 1500000 vertex correspondence budget")
        if (
            len(target_data.vertices) > _MAX_POINTS
            or len(target_data.loops) > _MAX_POINTS * 6
        ):
            raise ValueError(
                "Target exceeds the correspondence budget (500000 vertices / 3000000 corners)"
            )
        source_data.calc_loop_triangles()
        if len(source_data.loop_triangles) > _MAX_TRIANGLES:
            raise ValueError("Source exceeds the 500000 triangle correspondence budget")
        vertices = [source.matrix_world @ v.co for v in source_data.vertices]
        lower = Vector(tuple(min(v[i] for v in vertices) for i in range(3)))
        upper = Vector(tuple(max(v[i] for v in vertices) for i in range(3)))
        diagonal = (upper - lower).length
        if not diagonal or not math.isfinite(diagonal):
            raise ValueError("Source has no finite non-zero world extent")
        derived_max = max_distance is None
        max_distance = diagonal * 0.05 if derived_max else float(max_distance)
        ambiguity = diagonal * 1e-6 if ambiguity is None else float(ambiguity)
        triangles = []
        for tri in source_data.loop_triangles:
            points = [vertices[i] for i in tri.vertices]
            if (points[1] - points[0]).cross(
                points[2] - points[0]
            ).length_squared > diagonal**4 * 1e-24:
                triangles.append(
                    {
                        "vertices": tuple(tri.vertices),
                        "loops": tuple(tri.loops),
                        "polygon": tri.polygon_index,
                        "points": points,
                    }
                )
        if not triangles:
            raise ValueError("Source has no non-degenerate triangles")
        parents = list(range(len(vertices)))

        def component(index):
            while parents[index] != index:
                parents[index] = parents[parents[index]]
                index = parents[index]
            return index

        for triangle in triangles:
            a, b, c = triangle["vertices"]
            parents[component(b)] = component(a)
            parents[component(c)] = component(a)
        for triangle in triangles:
            triangle["component"] = component(triangle["vertices"][0])
        tree = BVHTree.FromPolygons(
            vertices,
            [t["vertices"] for t in triangles],
            all_triangles=True,
            epsilon=0.0,
        )
        uv_values = {
            layer.name: [Vector(tuple(value.uv)) for value in layer.data]
            for layer in source_data.uv_layers
        }
        color_values = {
            layer.name: {
                "domain": layer.domain,
                "data_type": layer.data_type,
                "values": [Vector(tuple(value.color)) for value in layer.data],
            }
            for layer in source_data.color_attributes
        }
        source_normals = [n.vector.copy() for n in source_data.corner_normals]
        # Validate only requested source channels, before any candidate exists.
        # A generic needs_review flag must never mask invalid transferred values.
        for channel in channels:
            active_channel = channel
            if channel == "uv":
                _finite(
                    (
                        c
                        for values in uv_values.values()
                        for value in values
                        for c in value
                    ),
                    "Source UV",
                )
            elif channel == "colors":
                for attribute in source_data.attributes:
                    if attribute.data_type in (
                        "FLOAT_COLOR",
                        "BYTE_COLOR",
                    ) and attribute.domain not in ("POINT", "CORNER"):
                        raise ValueError(
                            f"Unsupported color layer {attribute.name!r}: domain {attribute.domain}; only POINT/CORNER are supported"
                        )
                _finite(
                    (
                        c
                        for layer in color_values.values()
                        for value in layer["values"]
                        for c in value
                    ),
                    "Source color",
                )
            elif channel == "normals":
                _finite(
                    (c for value in source_normals for c in value),
                    "Source corner normal",
                )
                if any(value.length_squared < 1e-20 for value in source_normals):
                    raise ValueError(
                        "Source contains undefined zero-length corner normals"
                    )
            elif channel == "vertex_groups":
                _finite(
                    (
                        g.weight
                        for vertex in source_data.vertices
                        for g in vertex.groups
                    ),
                    "Source vertex-group weight",
                )
                if any(
                    g.group >= len(source.vertex_groups)
                    for vertex in source_data.vertices
                    for g in vertex.groups
                ):
                    raise ValueError("Source weights reference missing vertex groups")
            elif channel == "shape_keys" and source_data.shape_keys:
                _finite(
                    (
                        c
                        for key in source_data.shape_keys.key_blocks
                        for value in key.data
                        for c in value.co
                    ),
                    "Source shape-key coordinate",
                )
        active_channel = None
        source_normal_matrix = source.matrix_world.to_3x3().inverted().transposed()
        target_normal_matrix = target.matrix_world.to_3x3().transposed()
        target_world_normal_matrix = (
            target.matrix_world.to_3x3().inverted().transposed()
        )
        max_candidates = 0

        def nearest(point, preferred_polygon=None, desired_normal=None):
            nonlocal max_candidates
            hit = tree.find_nearest(point)
            if hit[0] is None or hit[3] > max_distance:
                return None
            candidates = tree.find_nearest_range(
                point, min(max_distance, hit[3] + ambiguity)
            )
            candidates = [
                h for h in candidates if h[0] is not None and h[3] <= max_distance
            ]
            if len(candidates) > 1024:
                raise ValueError(
                    "More than 1024 nearby source triangles match one sample; reduce ambiguity_distance or isolate the intended source surface"
                )
            if not candidates:
                candidates = [hit]

            # A per-face hint resolves UV-seam vertex ties without welding corners.
            def priority(value):
                normal_score = (
                    value[1].dot(desired_normal) if desired_normal is not None else 0.0
                )
                return (
                    0 if triangles[value[2]]["polygon"] == preferred_polygon else 1,
                    -normal_score,
                    value[3],
                    value[2],
                )

            candidates.sort(key=priority)
            max_candidates = max(max_candidates, len(candidates))
            selected = candidates[0]
            triangle = triangles[selected[2]]
            weights = _weights(selected[0], triangle["points"])
            return {
                "triangle": selected[2],
                "weights": weights,
                "distance": float(selected[3]),
                "ties": candidates,
            }

        def discontinuous(match):
            if len(match["ties"]) < 2:
                return False
            selected = triangles[match["triangle"]]
            for hit in match["ties"][1:]:
                other = triangles[hit[2]]
                if selected["component"] != other["component"]:
                    return True
                if (
                    source_data.polygons[selected["polygon"]].material_index
                    != source_data.polygons[other["polygon"]].material_index
                ):
                    return True
                weights = _weights(hit[0], other["points"])
                for values in uv_values.values() if "uv" in channels else []:
                    left = _interpolate(
                        [values[i] for i in selected["loops"]], match["weights"]
                    )
                    right = _interpolate([values[i] for i in other["loops"]], weights)
                    if (left - right).length > 1e-5:
                        return True
                if "colors" in channels:
                    for color in color_values.values():
                        if color["domain"] not in ("POINT", "CORNER"):
                            continue
                        key = "vertices" if color["domain"] == "POINT" else "loops"
                        left = _interpolate(
                            [color["values"][i] for i in selected[key]],
                            match["weights"],
                        )
                        right = _interpolate(
                            [color["values"][i] for i in other[key]], weights
                        )
                        if (left - right).length > 1e-5:
                            return True
                if "normals" in channels:
                    left_normal = _interpolate(
                        [source_normals[i] for i in selected["loops"]], match["weights"]
                    )
                    right_normal = _interpolate(
                        [source_normals[i] for i in other["loops"]], weights
                    )
                    if (
                        left_normal.length_squared
                        and right_normal.length_squared
                        and left_normal.normalized().dot(right_normal.normalized())
                        < 1.0 - 1e-6
                    ):
                        return True
            return False

        vertex_matches = [
            nearest(target.matrix_world @ v.co) for v in target_data.vertices
        ]
        face_matches, corner_matches = [], [None] * len(target_data.loops)
        ambiguous_corners = 0
        ambiguous_faces = 0
        from .attribute_audit import source_chart_ids

        chart_ids = (
            source_chart_ids(source_data) if "uv" in channels and uv_values else {}
        )
        chart_crossings = {layer: 0 for layer in chart_ids}
        crossed_uv_faces = 0
        crossing_faces = 0
        for polygon in target_data.polygons:
            center = sum(
                (
                    target.matrix_world @ target_data.vertices[i].co
                    for i in polygon.vertices
                ),
                Vector(),
            ) / len(polygon.vertices)
            normal = (target_world_normal_matrix @ polygon.normal).normalized()
            face_match = nearest(center, desired_normal=normal)
            face_matches.append(face_match)
            preferred = (
                triangles[face_match["triangle"]]["polygon"] if face_match else None
            )
            if face_match and discontinuous(face_match):
                ambiguous_faces += 1
            mapped_polygons = set()
            for loop_index in polygon.loop_indices:
                point = (
                    target.matrix_world
                    @ target_data.vertices[
                        target_data.loops[loop_index].vertex_index
                    ].co
                )
                match = nearest(point, preferred, normal)
                corner_matches[loop_index] = match
                if match:
                    mapped_polygons.add(triangles[match["triangle"]]["polygon"])
                    if discontinuous(match):
                        ambiguous_corners += 1
            sampled_polygons = mapped_polygons | (
                {preferred} if preferred is not None else set()
            )
            crosses_uv = False
            for layer, ids in chart_ids.items():
                if len({ids[p] for p in sampled_polygons}) > 1:
                    chart_crossings[layer] += 1
                    crosses_uv = True
            crossed_uv_faces += int(crosses_uv)
            # Different source polygons alone need not imply a seam, but if the
            # patch has different material IDs a single target face cannot carry it.
            if (
                len({source_data.polygons[p].material_index for p in mapped_polygons})
                > 1
            ):
                crossing_faces += 1
        matched_vertices = sum(m is not None for m in vertex_matches)
        matched_corners = sum(m is not None for m in corner_matches)
        matched_faces = sum(m is not None for m in face_matches)
        distances = [m["distance"] for m in vertex_matches if m]
        report["mapping"] = {
            "coordinate_space": "scene_world",
            "source_geometry": "base_mesh",
            "target_geometry": "base_mesh",
            "method": "nearest_triangle_barycentric_with_face_corner_hints",
            "source_scope": "specified_source_object_only",
            "source_connected_components": len({t["component"] for t in triangles}),
            "max_distance": max_distance,
            "max_distance_derived": derived_max,
            "default_distance_reference": "source_world_aabb_diagonal * 0.05",
            "source_world_diagonal": diagonal,
            "ambiguity_distance": ambiguity,
            "matched_vertices": matched_vertices,
            "total_vertices": len(vertex_matches),
            "matched_corners": matched_corners,
            "total_corners": len(corner_matches),
            "matched_faces": matched_faces,
            "total_faces": len(face_matches),
            "vertex_coverage": matched_vertices / len(vertex_matches),
            "corner_coverage": matched_corners / len(corner_matches),
            "face_coverage": matched_faces / len(face_matches),
            "max_matched_vertex_distance": max(distances, default=None),
            "unmatched_vertex_sample": [
                i for i, m in enumerate(vertex_matches) if m is None
            ][:20],
            "ambiguous_corners": ambiguous_corners,
            "ambiguous_face_centers": ambiguous_faces,
            "possible_cross_material_faces": crossing_faces,
            "possible_cross_uv_chart_faces": crossed_uv_faces,
            "possible_cross_uv_chart_faces_by_layer": chart_crossings,
            "maximum_nearest_ties": max_candidates,
            "discarded_degenerate_source_triangles": len(source_data.loop_triangles)
            - len(triangles),
        }
        if derived_max:
            report["warnings"].append(
                "max_distance was derived from source world-space bounds; set an explicit threshold for the asset scale."
            )
        if (
            matched_vertices < len(vertex_matches)
            or matched_corners < len(corner_matches)
            or matched_faces < len(face_matches)
        ):
            report["warnings"].append(
                "Correspondence coverage is partial. Unmatched samples are not source-derived; review the uncovered regions."
            )
        if ambiguous_corners or ambiguous_faces:
            report["warnings"].append(
                "Nearby surface / UV seam / material-boundary correspondence is ambiguous. Per-face hints select one mapping; inspect seams and separate instances."
            )
        if crossed_uv_faces:
            report["warnings"].append(
                "Mapped samples on a target face cross source UV charts. Split the target face at the seam or unwrap it before delivery."
            )
        if crossing_faces:
            report["warnings"].append(
                "Some target faces span multiple source material regions. One material per face cannot reproduce a boundary inside an unsplit target face."
            )
        report["warnings"].append(
            "Nearest-surface interpolation does not recover deleted geometric detail or guarantee semantic correspondence between nearby parts."
        )
        if any(m.show_viewport for m in source.modifiers) or any(
            m.show_viewport for m in target.modifiers
        ):
            report["warnings"].append(
                "Mapping uses base meshes, not evaluated modifiers. Apply/evaluate the desired geometry on separate copies before transfer."
            )
        if any(
            obj.data.shape_keys
            and any(abs(key.value) > 1e-12 for key in obj.data.shape_keys.key_blocks)
            for obj in (source, target)
        ):
            report["warnings"].append(
                "Active shape-key values are not evaluated for correspondence; base mesh coordinates are sampled."
            )
        known_attributes = set(uv_values) | {
            "position",
            "material_index",
            "custom_normal",
        }
        report["not_transferred"] = [
            f"attribute:{a.name}:{a.domain}:{a.data_type}"
            for a in source_data.attributes
            if not a.name.startswith(".") and a.name not in known_attributes
        ]
        report["not_transferred"] += [f"object_property:{key}" for key in source.keys()]
        report["not_transferred"] += [
            f"mesh_property:{key}" for key in source_data.keys()
        ]
        for channel in _CHANNELS:
            if channel not in channels:
                if channel == "shape_keys" and source_data.shape_keys:
                    report["not_transferred"].append("shape_keys")
                elif channel == "uv":
                    report["not_transferred"] += ["uv:" + name for name in uv_values]
                elif channel == "materials" and len(source.material_slots):
                    report["not_transferred"].append("materials")
                elif channel == "vertex_groups" and len(source.vertex_groups):
                    report["not_transferred"].append("vertex_groups")
                elif channel == "normals" and source_data.has_custom_normals:
                    report["not_transferred"].append("custom_normals")
        candidate_data = target_data.copy()
        candidate = target.copy()
        candidate.data = candidate_data
        candidate.name = target.name + "_Attributes_" + uuid.uuid4().hex[:8]
        # Linking does not change selection or either original's visibility.
        bpy.context.scene.collection.objects.link(candidate)
        present = {
            "uv": bool(uv_values),
            "materials": bool(source.material_slots),
            "colors": bool(color_values),
            "vertex_groups": bool(source.vertex_groups),
            "shape_keys": bool(
                source_data.shape_keys and len(source_data.shape_keys.key_blocks) > 1
            ),
            # Blender supplies derived corner normals even without a custom layer.
            # Preserve authored target normals if the source only has calculated values.
            "normals": bool(
                source_data.has_custom_normals or not target_data.has_custom_normals
            ),
        }
        original_coordinates = [v.co.copy() for v in target_data.vertices]
        for channel in channels:
            active_channel = channel
            channel_report = {"status": "transferred"}
            report["channels"][channel] = channel_report
            if not present[channel]:
                if missing_source == "error":
                    raise ValueError(f"Requested source channel is missing: {channel}")
                channel_report.update(status="not_present", target_preserved=True)
                continue
            if channel in ("uv", "colors", "vertex_groups"):
                channel_report["named_layer_mode"] = named_mode
            if channel == "uv":
                if named_mode == "replace":
                    for key in set(candidate_data.uv_layers.keys()) - uv_values.keys():
                        candidate_data.uv_layers.remove(candidate_data.uv_layers[key])
                for name, values in uv_values.items():
                    layer = candidate_data.uv_layers.get(
                        name
                    ) or candidate_data.uv_layers.new(name=name)
                    for index, match in enumerate(corner_matches):
                        if match:
                            triangle = triangles[match["triangle"]]
                            layer.data[index].uv = _interpolate(
                                [values[i] for i in triangle["loops"]], match["weights"]
                            )
                if uv_values:
                    candidate_data.uv_layers.active_index = (
                        candidate_data.uv_layers.find(source_data.uv_layers.active.name)
                        if source_data.uv_layers.active
                        else 0
                    )
                    for source_layer in source_data.uv_layers:
                        if source_layer.active_render:
                            candidate_data.uv_layers[
                                source_layer.name
                            ].active_render = True
                channel_report.update(
                    layers=list(uv_values),
                    matched=matched_corners,
                    total=len(corner_matches),
                    coverage=matched_corners / len(corner_matches),
                )
                if not uv_values:
                    channel_report["status"] = "not_present"
                elif matched_corners < len(corner_matches):
                    channel_report["status"] = "partial"
                _finite(
                    (
                        c
                        for name in uv_values
                        for value in candidate_data.uv_layers[name].data
                        for c in value.uv
                    ),
                    "Candidate UV",
                )
            elif channel == "materials":
                source_materials = [slot.material for slot in source.material_slots]
                if source_materials:
                    if any(
                        p.material_index >= len(source_materials)
                        for p in source_data.polygons
                    ):
                        raise ValueError(
                            "Source polygon material indices reference missing material slots"
                        )
                    old_indices = [p.material_index for p in candidate_data.polygons]
                    target_materials = [slot.material for slot in target.material_slots]
                    candidate_data.materials.clear()
                    for mat in source_materials:
                        candidate_data.materials.append(mat)
                    unmatched_materials = {}
                    for i, match in enumerate(face_matches):
                        if match:
                            candidate_data.polygons[
                                i
                            ].material_index = source_data.polygons[
                                triangles[match["triangle"]]["polygon"]
                            ].material_index
                        elif target_materials:
                            old = min(old_indices[i], len(target_materials) - 1)
                            if old not in unmatched_materials:
                                unmatched_materials[old] = len(candidate_data.materials)
                                candidate_data.materials.append(target_materials[old])
                            candidate_data.polygons[
                                i
                            ].material_index = unmatched_materials[old]
                        else:
                            candidate_data.polygons[i].material_index = 0
                    # Object-linked material overrides also must resolve to source slots.
                    for slot in candidate.material_slots:
                        slot.link = "DATA"
                channel_report.update(
                    material_slots=[m.name if m else None for m in source_materials],
                    matched=matched_faces,
                    total=len(face_matches),
                    coverage=matched_faces / len(face_matches),
                )
                if not source_materials:
                    channel_report["status"] = "not_present"
                elif matched_faces < len(face_matches):
                    channel_report["status"] = "partial"
            elif channel == "normals":
                values = [n.vector.copy() for n in candidate_data.corner_normals]
                for index, match in enumerate(corner_matches):
                    if match:
                        triangle = triangles[match["triangle"]]
                        normal = _interpolate(
                            [
                                (source_normal_matrix @ source_normals[i]).normalized()
                                for i in triangle["loops"]
                            ],
                            match["weights"],
                        )
                        if normal.length_squared < 1e-20:
                            raise ValueError("Interpolated corner normal is undefined")
                        values[index] = (
                            target_normal_matrix @ normal.normalized()
                        ).normalized()
                for i, match in enumerate(face_matches):
                    if match:
                        candidate_data.polygons[i].use_smooth = source_data.polygons[
                            triangles[match["triangle"]]["polygon"]
                        ].use_smooth
                candidate_data.normals_split_custom_set(values)
                _finite(
                    (
                        c
                        for value in candidate_data.corner_normals
                        for c in value.vector
                    ),
                    "Candidate corner normal",
                )
                channel_report.update(
                    matched=matched_corners,
                    total=len(corner_matches),
                    coverage=matched_corners / len(corner_matches),
                    source_had_custom_normals=bool(source_data.has_custom_normals),
                )
                if matched_corners < len(corner_matches):
                    channel_report["status"] = "partial"
            elif channel == "vertex_groups":
                groups = list(source.vertex_groups)
                source_weights = [
                    {g.group: float(g.weight) for g in v.groups}
                    for v in source_data.vertices
                ]
                replaced_target_groups = []
                if named_mode != "merge":
                    replaced_target_groups = list(candidate.vertex_groups.keys())
                    candidate.vertex_groups.clear()
                for group in groups:
                    copied = candidate.vertex_groups.get(
                        group.name
                    ) or candidate.vertex_groups.new(name=group.name)
                    copied.lock_weight = group.lock_weight
                    for index, match in enumerate(vertex_matches):
                        if match:
                            triangle = triangles[match["triangle"]]
                            weight = sum(
                                source_weights[v].get(group.index, 0.0) * w
                                for v, w in zip(triangle["vertices"], match["weights"])
                            )
                            _finite([weight], "Interpolated vertex-group weight")
                            if weight > 0:
                                copied.add(
                                    [index], max(0.0, min(1.0, weight)), "REPLACE"
                                )
                            elif named_mode == "merge":
                                copied.remove([index])
                channel_report.update(
                    groups=[g.name for g in groups],
                    replaced_target_groups=replaced_target_groups,
                    matched=matched_vertices,
                    total=len(vertex_matches),
                    coverage=matched_vertices / len(vertex_matches),
                    unmatched_behavior="target_weight_preserved"
                    if named_mode == "merge"
                    else "no_source_weight",
                )
                if not groups:
                    channel_report["status"] = "not_present"
                elif matched_vertices < len(vertex_matches):
                    channel_report["status"] = "partial"
                _finite(
                    (
                        g.weight
                        for vertex in candidate_data.vertices
                        for g in vertex.groups
                    ),
                    "Candidate vertex-group weight",
                )
            elif channel == "shape_keys":
                source_keys = source_data.shape_keys
                if source_keys is None or not source_keys.key_blocks:
                    channel_report["status"] = "not_present"
                    continue
                if not source_keys.use_relative:
                    raise ValueError(
                        "Absolute/time-based source shape keys are not supported; only explicit relative displacement transfer is supported"
                    )
                candidate.shape_key_clear()
                basis = candidate.shape_key_add(
                    name=source_keys.key_blocks[0].name, from_mix=False
                )
                blocks = {source_keys.key_blocks[0].name: basis}
                source_blocks = {key.name: key for key in source_keys.key_blocks}
                for key in list(source_keys.key_blocks)[1:]:
                    blocks[key.name] = candidate.shape_key_add(
                        name=key.name, from_mix=False
                    )
                displacement_matrix = (
                    target.matrix_world.to_3x3().inverted()
                    @ source.matrix_world.to_3x3()
                )
                completed = {source_keys.key_blocks[0].name}
                pending = set(blocks) - completed
                while pending:
                    progressed = False
                    for name in list(pending):
                        key = source_blocks[name]
                        relative_name = key.relative_key.name
                        if relative_name not in completed:
                            continue
                        result_key = blocks[name]
                        relative = blocks[relative_name]
                        for index, match in enumerate(vertex_matches):
                            if match:
                                triangle = triangles[match["triangle"]]
                                delta = _interpolate(
                                    [
                                        key.data[v].co - key.relative_key.data[v].co
                                        for v in triangle["vertices"]
                                    ],
                                    match["weights"],
                                )
                                result_key.data[index].co = (
                                    relative.data[index].co
                                    + displacement_matrix @ delta
                                )
                            else:
                                result_key.data[index].co = relative.data[index].co
                        result_key.relative_key = relative
                        result_key.slider_min = key.slider_min
                        result_key.slider_max = key.slider_max
                        result_key.interpolation = key.interpolation
                        result_key.value = 0.0
                        # A copied name may be remapped by Blender; actual groups use source names.
                        result_key.vertex_group = (
                            key.vertex_group
                            if "vertex_groups" in channels
                            and key.vertex_group in candidate.vertex_groups
                            else ""
                        )
                        if key.vertex_group and not result_key.vertex_group:
                            report["not_transferred"].append(
                                "shape_key_vertex_group_mask:"
                                + key.name
                                + ":"
                                + key.vertex_group
                            )
                        completed.add(name)
                        pending.remove(name)
                        progressed = True
                    if not progressed:
                        raise ValueError(
                            "Shape key relative references contain an unsupported cycle"
                        )
                candidate.data.shape_keys.animation_data_clear()
                _finite(
                    (
                        c
                        for key in candidate_data.shape_keys.key_blocks
                        for value in key.data
                        for c in value.co
                    ),
                    "Candidate shape-key coordinate",
                )
                report["not_transferred"].append("shape_key_animation_and_drivers")
                report["warnings"].append(
                    "Shape-key relative displacements were interpolated; values start at zero. Animation, drivers and exact expressions are not reconstructed."
                )
                channel_report.update(
                    keys=list(blocks),
                    matched=matched_vertices,
                    total=len(vertex_matches),
                    coverage=matched_vertices / len(vertex_matches),
                    values_initialized_to_zero=True,
                    animation_transferred=False,
                )
                if matched_vertices < len(vertex_matches):
                    channel_report["status"] = "partial"
            elif channel == "colors":
                if named_mode == "replace":
                    for key in (
                        set(candidate_data.color_attributes.keys())
                        - color_values.keys()
                    ):
                        candidate_data.color_attributes.remove(
                            candidate_data.color_attributes[key]
                        )
                layers = []
                for name, captured in color_values.items():
                    domain, data_type = captured["domain"], captured["data_type"]
                    if domain not in ("POINT", "CORNER") or data_type not in (
                        "FLOAT_COLOR",
                        "BYTE_COLOR",
                    ):
                        raise ValueError(
                            f"Unsupported color layer {name!r}: {domain}/{data_type}; only POINT/CORNER FLOAT_COLOR/BYTE_COLOR are supported"
                        )
                    existing = candidate_data.attributes.get(name)
                    layer = candidate_data.color_attributes.get(name)
                    replaced = None
                    if existing is not None and layer is None:
                        raise ValueError(
                            f"Color layer name {name!r} conflicts with a non-color target attribute; refusing to delete it"
                        )
                    if layer is not None and (
                        layer.domain != domain or layer.data_type != data_type
                    ):
                        replaced = {
                            "domain": layer.domain,
                            "data_type": layer.data_type,
                        }
                        candidate_data.color_attributes.remove(layer)
                        layer = None
                    if layer is None:
                        layer = candidate_data.color_attributes.new(
                            name=name, type=data_type, domain=domain
                        )
                    if layer.name != name:
                        raise ValueError(
                            "Blender renamed a color layer instead of retaining its source name"
                        )
                    matches = vertex_matches if domain == "POINT" else corner_matches
                    key = "vertices" if domain == "POINT" else "loops"
                    matched = 0
                    for index, match in enumerate(matches):
                        if match:
                            triangle = triangles[match["triangle"]]
                            value = _interpolate(
                                [captured["values"][i] for i in triangle[key]],
                                match["weights"],
                            )
                            # .color represents linear RGBA for both storage types.
                            # BYTE_COLOR conversion/quantization is Blender's own.
                            layer.data[index].color = value
                            matched += 1
                    layers.append(
                        {
                            "name": name,
                            "domain": domain,
                            "data_type": data_type,
                            "matched": matched,
                            "total": len(matches),
                            "coverage": matched / len(matches),
                            "replaced_target_schema": replaced,
                        }
                    )
                    _finite(
                        (c for value in layer.data for c in value.color),
                        "Candidate color",
                    )
                    report["not_transferred"] = [
                        entry
                        for entry in report["not_transferred"]
                        if entry != f"attribute:{name}:{domain}:{data_type}"
                    ]
                if layers:
                    active = source_data.color_attributes.active_color
                    if active is not None:
                        candidate_data.color_attributes.active_color_name = active.name
                    render_index = source_data.color_attributes.render_color_index
                    if 0 <= render_index < len(source_data.color_attributes):
                        candidate_data.color_attributes.render_color_index = (
                            candidate_data.color_attributes.find(
                                source_data.color_attributes[render_index].name
                            )
                        )
                channel_report.update(
                    layers=layers,
                    color_space="linear_rgba",
                    byte_color_quantized=any(
                        layer["data_type"] == "BYTE_COLOR" for layer in layers
                    ),
                    unmatched_behavior="existing_matching_layer_or_Blender_default",
                )
                if not layers:
                    channel_report["status"] = "not_present"
                elif any(layer["matched"] < layer["total"] for layer in layers):
                    channel_report["status"] = "partial"
        candidate_data.update()
        if len(candidate_data.vertices) != len(original_coordinates) or any(
            (v.co - old).length > 1e-7
            for v, old in zip(candidate_data.vertices, original_coordinates)
        ):
            raise ValueError(
                "Attribute transfer unexpectedly changed target base geometry"
            )
        report["candidate_object"] = candidate.name
        uncertain = (
            matched_vertices < len(vertex_matches)
            or matched_corners < len(corner_matches)
            or matched_faces < len(face_matches)
            or ambiguous_corners
            or ambiguous_faces
            or crossing_faces
            or crossed_uv_faces
            or report["not_transferred"]
            or any(v["status"] != "transferred" for v in report["channels"].values())
        )
        report["status"] = "needs_review" if uncertain else "transferred"
        report["geometry_modified"] = False
        report["originals_modified"] = False
        return report
    except Exception as exc:
        if candidate is not None:
            import bpy

            bpy.data.objects.remove(candidate, do_unlink=True)
        if candidate_data is not None and candidate_data.users == 0:
            import bpy

            bpy.data.meshes.remove(candidate_data)
        for channel_report in report["channels"].values():
            channel_report["attempted_status"] = channel_report["status"]
            channel_report["status"] = "rolled_back"
        if active_channel:
            report["channels"][active_channel] = {"status": "failed", "error": str(exc)}
        report.update(
            status="failed",
            candidate_object=None,
            error={"type": type(exc).__name__, "message": str(exc)},
            originals_modified=False,
        )
        return report
