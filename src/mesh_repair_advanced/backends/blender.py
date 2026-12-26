"""Blender-native mesh operations; importable without Blender installed.

All operations consume/return plain triangle arrays. They never edit scene objects.
BVH checks are floating-point candidate tests, not exact-kernel certificates.
"""

from __future__ import annotations

import importlib
import math
from typing import Any

import numpy as np

from ..models import BackendUnavailable, MeshData
from .surgery import ACTIONS as SURGERY_ACTIONS
from .remeshing import ACTIONS as REMESHING_ACTIONS
from .intersection_cut import ACTIONS as INTERSECTION_ACTIONS


def _runtime():
    try:
        return importlib.import_module("bpy"), importlib.import_module("bmesh")
    except ImportError as exc:
        raise BackendUnavailable(
            "Blender backend requires bpy: run this call inside Blender Python, "
            "or choose the numpy/native backend."
        ) from exc


def _triangles(mesh):
    return np.asarray(mesh.faces, dtype=np.int64)


def _intersection_pairs(vertices, faces):
    from mathutils.bvhtree import BVHTree
    from mathutils import Vector

    triangles = [tuple(map(int, f)) for f in faces]
    tree = BVHTree.FromPolygons(
        [Vector(tuple(v)) for v in vertices],
        triangles,
        all_triangles=True,
        epsilon=0.0,
    )
    return [
        (a, b)
        for a, b in tree.overlap(tree)
        if a < b and not set(triangles[a]).intersection(triangles[b])
    ]


def _bmesh(mesh):
    _, bmesh = _runtime()
    bm = bmesh.new()
    try:
        for v in mesh.vertices:
            bm.verts.new(tuple(v))
        bm.verts.ensure_lookup_table()
        for f in mesh.faces:
            try:
                bm.faces.new([bm.verts[int(i)] for i in f])
            except ValueError as exc:
                raise ValueError(
                    "Run clean before this operation: duplicate or degenerate faces"
                ) from exc
        bm.verts.index_update()
        bm.faces.index_update()
        return bm
    except Exception:
        bm.free()
        raise


def _arrays(bm):
    _, bmesh = _runtime()
    if any(len(f.verts) != 3 for f in bm.faces):
        bmesh.ops.triangulate(bm, faces=list(bm.faces))
    bm.verts.index_update()
    bm.faces.index_update()
    return (
        np.asarray([v.co[:] for v in bm.verts], dtype=np.float64).reshape((-1, 3)),
        np.asarray(
            [[v.index for v in f.verts] for f in bm.faces], dtype=np.int64
        ).reshape((-1, 3)),
    )


def _result(source, vertices, faces, operation, details=None):
    result = source.copy()
    result.vertices = np.ascontiguousarray(vertices, dtype=np.float64)
    result.faces = np.ascontiguousarray(faces, dtype=np.int64)
    result.metadata["blender_operation"] = {"name": operation, **(details or {})}
    preserved = operation in ("orient", "fix_self_intersections", "smooth_region")
    if operation == "fill_holes":
        preserved = np.array_equal(result.faces, source.faces) and len(
            result.vertices
        ) == len(source.vertices)
    result.metadata["topology_preserved"] = preserved
    return result


def _integer(parameters, name, default, minimum, maximum):
    value = parameters.get(name, default)
    if (
        isinstance(value, bool)
        or not isinstance(value, int)
        or not minimum <= value <= maximum
    ):
        raise ValueError(f"{name} must be an integer in [{minimum}, {maximum}]")
    return value


class BlenderBackend:
    name = "blender"
    supported_actions = (
        (
            "clean",
            "orient",
            "fill_holes",
            "fix_self_intersections",
            "voxel_remesh",
            "weld_vertices",
            "remove_loose_geometry",
            "dissolve_degenerate",
            "smooth_region",
            "decimate",
            "solidify",
            "remove_components",
            "union_components",
            "repair_non_manifold",
        )
        + SURGERY_ACTIONS
        + REMESHING_ACTIONS
        + INTERSECTION_ACTIONS
    )

    def __init__(self):
        _runtime()

    def inspect(self, mesh: MeshData) -> dict[str, Any]:
        from .numpy_backend import NumpyBackend

        report = NumpyBackend().inspect_topology(mesh)
        pairs = _intersection_pairs(mesh.vertices, mesh.faces)
        report["limitations"] = [
            "BVH excludes shared-vertex triangle pairs and does not certify exact non-intersection.",
            "This call inspects one object; intersections with other asset objects are not checked.",
        ]
        report.update(
            {
                "self_intersection": bool(pairs),
                "self_intersection_candidates": len(pairs),
                "self_intersection_check": "blender_bvh_non_adjacent_triangles",
                "self_intersection_verified": False,
                "self_intersection_limitations": [
                    "Floating-point BVH candidates, not an exact-kernel certificate.",
                    "Triangles sharing a vertex are excluded; such intersections are not verified.",
                ],
            }
        )
        return report

    def apply(
        self, mesh: MeshData, operation: str, parameters: dict | None = None
    ) -> MeshData:
        from ..operations import validate_operation

        parameters = validate_operation(operation, parameters)
        if operation not in self.supported_actions:
            raise ValueError(f"Unsupported Blender operation: {operation}")
        if operation in SURGERY_ACTIONS:
            from .surgery import execute

            return execute(mesh, operation, parameters)
        if operation in REMESHING_ACTIONS:
            from .remeshing import execute

            return execute(mesh, operation, parameters)
        if operation in INTERSECTION_ACTIONS:
            from .intersection_cut import execute

            return execute(mesh, operation, parameters)
        allowed = {
            "clean": {"distance"},
            "orient": {"shell_mode"},
            "fill_holes": {"max_edges", "region"},
            "fix_self_intersections": {"max_rounds", "iterations", "strength"},
            "voxel_remesh": {"voxel_size"},
            "weld_vertices": {"distance", "region"},
            "remove_loose_geometry": set(),
            "dissolve_degenerate": {"distance"},
            "smooth_region": {"region", "iterations", "strength"},
            "decimate": {"ratio", "target_faces"},
            "solidify": {"thickness", "offset"},
            "remove_components": {"component_indices"},
            "union_components": set(),
            "repair_non_manifold": {"strategy"},
        }[operation]
        if set(parameters) - allowed:
            raise ValueError(
                f"Unexpected parameters: {sorted(set(parameters) - allowed)}"
            )
        if operation == "clean":
            from .numpy_backend import NumpyBackend

            if parameters.get("distance", 0.0) != 0.0:
                raise ValueError(
                    "clean only merges exactly coincident vertices; distance must be 0"
                )
            backend = NumpyBackend()
            report = backend.inspect(mesh)
            if not any(
                report[k]
                for k in (
                    "duplicate_vertices",
                    "degenerate_faces",
                    "duplicate_faces",
                    "unused_vertices",
                )
            ):
                result = mesh.copy()
                result.metadata["topology_preserved"] = True
                return result
            return backend.apply(mesh, "clean", {})
        if operation == "fix_self_intersections":
            return self._fix_self_intersections(mesh, parameters)
        if operation == "voxel_remesh":
            return self._voxel_remesh(mesh, parameters)
        if operation == "orient":
            # Winding is combinatorial. Preserve double precision instead of
            # round-tripping coordinates through BMesh float32.
            from .numpy_backend import NumpyBackend

            result = NumpyBackend().apply(mesh, "orient", parameters)
            result.metadata["blender_operation"] = {
                "name": "orient",
                "method": "edge_winding_and_shell_orientation",
                **result.metadata["orientation"],
            }
            return result
        if operation in ("weld_vertices", "dissolve_degenerate", "repair_non_manifold"):
            return self._topology_edit(mesh, operation, parameters)
        if operation == "remove_loose_geometry":
            used = np.unique(mesh.faces)
            mapping = np.full(len(mesh.vertices), -1, dtype=np.int64)
            mapping[used] = np.arange(len(used))
            result = _result(
                mesh,
                mesh.vertices[used],
                mapping[mesh.faces],
                operation,
                {"removed_unreferenced_vertices": len(mesh.vertices) - len(used)},
            )
            result.metadata["topology_preserved"] = len(used) == len(mesh.vertices)
            return result
        if operation == "smooth_region":
            return self._smooth_region(mesh, parameters)
        if operation in ("decimate", "solidify"):
            return self._modifier_operation(mesh, operation, parameters)
        if operation == "remove_components":
            return self._remove_components(mesh, parameters)
        if operation == "union_components":
            return self._union_components(mesh)
        _, bmesh = _runtime()
        bm = _bmesh(mesh)
        try:
            max_edges = _integer(parameters, "max_edges", 0, 0, 1000000)
            boundary = [edge for edge in bm.edges if edge.is_boundary]
            if "region" in parameters:
                from ..localization import resolve_region

                selected = set(
                    resolve_region(mesh, parameters["region"])["vertex_indices"]
                )
                # Select complete boundary components only. Passing a single
                # edge of a loop to a native fill operator must not silently
                # close the rest of a user-protected opening.
                pending = set(boundary)
                chosen = []
                while pending:
                    first = pending.pop()
                    stack = [first]
                    component = [first]
                    while stack:
                        current = stack.pop()
                        for vertex in current.verts:
                            for edge in vertex.link_edges:
                                if edge in pending:
                                    pending.remove(edge)
                                    stack.append(edge)
                                    component.append(edge)
                    if all(
                        vertex.index in selected
                        for edge in component
                        for vertex in edge.verts
                    ):
                        chosen.extend(component)
                boundary = chosen
            if boundary:
                bmesh.ops.holes_fill(bm, edges=boundary, sides=max_edges)
            vertices, faces = _arrays(bm)
            if len(vertices) == len(mesh.vertices):
                # These operations only change faces. Do not quantize existing
                # vertices outside a selected boundary region through BMesh.
                vertices = mesh.vertices.copy()
            return _result(mesh, vertices, faces, operation)
        finally:
            bm.free()

    def _fix_self_intersections(self, mesh, parameters):
        max_rounds = _integer(parameters, "max_rounds", 12, 1, 100)
        iterations = _integer(parameters, "iterations", 4, 1, 100)
        strength = parameters.get("strength", 0.45)
        if (
            isinstance(strength, bool)
            or not isinstance(strength, (int, float))
            or not math.isfinite(strength)
            or not 0 < strength <= 1
        ):
            raise ValueError("strength must be finite and in (0, 1]")
        vertices = np.asarray(mesh.vertices, dtype=np.float64).copy()
        faces = _triangles(mesh)
        edges = np.unique(
            np.sort(
                np.concatenate([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]]),
                axis=1,
            ),
            axis=0,
        )
        degree = np.bincount(edges.ravel(), minlength=len(vertices)).astype(float)
        degree[degree == 0] = 1
        trajectory = []
        for round_index in range(max_rounds + 1):
            pairs = _intersection_pairs(vertices, faces)
            trajectory.append(
                {"round": round_index, "intersection_candidates": len(pairs)}
            )
            if not pairs or round_index == max_rounds:
                break
            seed = np.zeros(len(vertices), dtype=bool)
            seed[np.unique(faces[np.asarray(pairs).ravel()].ravel())] = True
            weights = seed.astype(float)
            frontier = seed.copy()
            for weight in (0.6, 0.2):
                expanded = frontier.copy()
                expanded[edges[np.any(frontier[edges], axis=1)].ravel()] = True
                weights[(weights == 0) & expanded] = weight
                frontier = expanded
            for _ in range(iterations):
                sums = np.zeros_like(vertices)
                np.add.at(sums, edges[:, 0], vertices[edges[:, 1]])
                np.add.at(sums, edges[:, 1], vertices[edges[:, 0]])
                vertices += (
                    strength * weights[:, None] * (sums / degree[:, None] - vertices)
                )
        return _result(
            mesh,
            vertices,
            faces,
            "fix_self_intersections",
            {
                "rounds": trajectory,
                "remaining_intersection_candidates": trajectory[-1][
                    "intersection_candidates"
                ],
                "preserves_vertex_indexing": True,
                "appearance_tradeoff": "Local relief may be softened. Validate displacement and appearance.",
            },
        )

    def _voxel_remesh(self, mesh, parameters):
        bpy, _ = _runtime()
        voxel_size = parameters.get("voxel_size")
        from ..reconstruction import validate_voxel_size

        validate_voxel_size(mesh.vertices, voxel_size)
        data = bpy.data.meshes.new("__mesh_repair_voxel_input")
        obj = None
        try:
            data.from_pydata(mesh.vertices.tolist(), [], mesh.faces.tolist())
            data.update()
            obj = bpy.data.objects.new("__mesh_repair_voxel_temp", data)
            bpy.context.scene.collection.objects.link(obj)
            data.remesh_voxel_size = float(voxel_size)
            data.use_remesh_preserve_volume = True
            with bpy.context.temp_override(
                object=obj,
                active_object=obj,
                selected_objects=[obj],
                selected_editable_objects=[obj],
            ):
                status = bpy.ops.object.voxel_remesh()
            if "FINISHED" not in status:
                raise RuntimeError(f"Blender voxel_remesh did not finish: {status}")
            obj.data.calc_loop_triangles()
            vertices = np.asarray(
                [v.co[:] for v in obj.data.vertices], dtype=np.float64
            )
            faces = np.asarray(
                [t.vertices[:] for t in obj.data.loop_triangles], dtype=np.int64
            )
            return _result(
                mesh,
                vertices,
                faces,
                "voxel_remesh",
                {"voxel_size": voxel_size, "topology_changed": True},
            )
        finally:
            current = obj.data if obj is not None else None
            if obj is not None:
                bpy.data.objects.remove(obj, do_unlink=True)
            for candidate in {m for m in (data, current) if m is not None}:
                if candidate.users == 0:
                    bpy.data.meshes.remove(candidate)

    def _smooth_region(self, mesh, parameters):
        from ..localization import resolve_region

        selection = resolve_region(mesh, parameters["region"])
        indices = np.asarray(selection["vertex_indices"], dtype=np.int64)
        if not len(indices):
            raise ValueError("Region selects no vertices")
        iterations = _integer(parameters, "iterations", 1, 1, 100)
        strength = float(parameters.get("strength", 0.25))
        edges = np.unique(
            np.sort(
                np.concatenate(
                    [
                        mesh.faces[:, [0, 1]],
                        mesh.faces[:, [1, 2]],
                        mesh.faces[:, [2, 0]],
                    ]
                ),
                axis=1,
            ),
            axis=0,
        )
        degree = np.bincount(edges.ravel(), minlength=len(mesh.vertices)).astype(float)
        vertices = mesh.vertices.copy()
        used = indices[degree[indices] > 0]
        for _ in range(iterations):
            sums = np.zeros_like(vertices)
            np.add.at(sums, edges[:, 0], vertices[edges[:, 1]])
            np.add.at(sums, edges[:, 1], vertices[edges[:, 0]])
            vertices[used] += strength * (
                sums[used] / degree[used, None] - vertices[used]
            )
        return _result(
            mesh,
            vertices,
            mesh.faces,
            "smooth_region",
            {
                "selected_vertices": len(indices),
                "region_fingerprint": selection.get("fingerprint"),
                "iterations": iterations,
                "strength": strength,
                "outside_vertices_unchanged": True,
            },
        )

    def _topology_edit(self, mesh, operation, parameters):
        _, bmesh = _runtime()
        if operation == "dissolve_degenerate":
            # BMesh refuses repeated-index and duplicate faces. Skip only those
            # explicit invalid faces; do not merge unrelated coincident vertices.
            bm = bmesh.new()
            seen = set()
            skipped = 0
            try:
                for vertex in mesh.vertices:
                    bm.verts.new(tuple(vertex))
                bm.verts.ensure_lookup_table()
                for face in mesh.faces:
                    key = tuple(sorted(map(int, face)))
                    if len(set(key)) < 3 or key in seen:
                        skipped += 1
                        continue
                    seen.add(key)
                    bm.faces.new([bm.verts[int(i)] for i in face])
                bmesh.ops.dissolve_degenerate(
                    bm, dist=float(parameters["distance"]), edges=list(bm.edges)
                )
                loose = [v for v in bm.verts if not v.link_faces]
                if loose:
                    bmesh.ops.delete(bm, geom=loose, context="VERTS")
                vertices, faces = _arrays(bm)
                if not len(faces):
                    raise ValueError("Dissolving degenerates would remove every face")
                return _result(
                    mesh,
                    vertices,
                    faces,
                    operation,
                    {"skipped_duplicate_or_invalid_faces": skipped},
                )
            finally:
                bm.free()
        bm = _bmesh(mesh)
        try:
            if operation == "weld_vertices":
                distance = float(parameters["distance"])
                diagonal = float(np.linalg.norm(np.ptp(mesh.vertices, axis=0)))
                if distance > diagonal * 0.25:
                    raise ValueError(
                        "weld distance exceeds one quarter of the mesh diagonal; use a local scale"
                    )
                original_index = bm.verts.layers.int.new("__repair_original_index")
                for index, vertex in enumerate(bm.verts):
                    vertex[original_index] = index
                if "region" in parameters:
                    from ..localization import resolve_region

                    selected = resolve_region(mesh, parameters["region"])[
                        "vertex_indices"
                    ]
                    vertices = [bm.verts[i] for i in selected]
                else:
                    vertices = list(bm.verts)
                bmesh.ops.remove_doubles(bm, verts=vertices, dist=distance)
                result_vertices, result_faces = _arrays(bm)
                # remove_doubles retains existing vertices; preserve their exact
                # original positions rather than quantizing the entire asset.
                result_vertices = np.asarray(
                    [mesh.vertices[v[original_index]] for v in bm.verts],
                    dtype=np.float64,
                )
                if not len(result_faces):
                    raise ValueError("Welding would remove every face")
                return _result(
                    mesh,
                    result_vertices,
                    result_faces,
                    operation,
                    {"distance": distance, "selected_vertices": len(vertices)},
                )
            # Split edges incident to more than two faces. The subsequent fan
            # split resolves bow-tie vertices while retaining every triangle.
            edges = [edge for edge in bm.edges if len(edge.link_faces) > 2]
            if edges:
                bmesh.ops.split_edges(bm, edges=edges)
            vertices, faces = _arrays(bm)
        finally:
            bm.free()
        vertices, faces, split_count = self._split_vertex_fans(vertices, faces)
        return _result(
            mesh,
            vertices,
            faces,
            operation,
            {
                "strategy": "split",
                "split_non_manifold_edges": len(edges),
                "duplicated_fan_vertices": split_count,
                "may_create_boundaries": True,
                "limitation": "Surface patch splitting does not reconstruct missing volume.",
            },
        )

    @staticmethod
    def _split_vertex_fans(vertices, faces):
        from collections import defaultdict

        incidents = defaultdict(list)
        edges = defaultdict(list)
        for face_index, face in enumerate(faces):
            for vertex in face:
                incidents[int(vertex)].append(face_index)
            for a, b in ((face[0], face[1]), (face[1], face[2]), (face[2], face[0])):
                edges[tuple(sorted((int(a), int(b))))].append(face_index)
        output = [vertex.copy() for vertex in vertices]
        result = faces.copy()
        splits = 0
        for vertex, incident in incidents.items():
            adjacency = {i: set() for i in incident}
            for face_index in incident:
                for other in faces[face_index]:
                    if other == vertex:
                        continue
                    neighbors = edges[tuple(sorted((vertex, int(other))))]
                    if len(neighbors) == 2:
                        adjacency[neighbors[0]].add(neighbors[1])
                        adjacency[neighbors[1]].add(neighbors[0])
            visited = set()
            fans = []
            for start in incident:
                if start in visited:
                    continue
                stack = [start]
                visited.add(start)
                fan = []
                while stack:
                    current = stack.pop()
                    fan.append(current)
                    for nxt in adjacency[current] - visited:
                        visited.add(nxt)
                        stack.append(nxt)
                fans.append(fan)
            for fan in fans[1:]:
                replacement = len(output)
                output.append(vertices[vertex].copy())
                splits += 1
                for i in fan:
                    result[i, result[i] == vertex] = replacement
        return np.asarray(output, dtype=np.float64), result, splits

    @staticmethod
    def _mesh_arrays(data):
        data.calc_loop_triangles()
        return (
            np.asarray([v.co[:] for v in data.vertices], dtype=np.float64),
            np.asarray([t.vertices[:] for t in data.loop_triangles], dtype=np.int64),
        )

    def _modifier_operation(self, mesh, operation, parameters):
        bpy, _ = _runtime()
        data = bpy.data.meshes.new("__mesh_repair_modifier_input")
        obj = None
        try:
            data.from_pydata(mesh.vertices.tolist(), [], mesh.faces.tolist())
            data.update()
            obj = bpy.data.objects.new("__mesh_repair_modifier_temp", data)
            bpy.context.scene.collection.objects.link(obj)
            if operation == "decimate":
                ratio = (
                    float(parameters["ratio"])
                    if "ratio" in parameters
                    else min(1.0, parameters["target_faces"] / len(mesh.faces))
                )
                modifier = obj.modifiers.new("Repair_Decimate", "DECIMATE")
                modifier.ratio = ratio
                modifier.use_collapse_triangulate = True
            else:
                modifier = obj.modifiers.new("Repair_Solidify", "SOLIDIFY")
                modifier.thickness = float(parameters["thickness"])
                modifier.offset = float(parameters.get("offset", 0))
                modifier.use_rim = True
                modifier.use_even_offset = True
            depsgraph = bpy.context.evaluated_depsgraph_get()
            evaluated = obj.evaluated_get(depsgraph)
            evaluated_data = evaluated.to_mesh(
                preserve_all_data_layers=True, depsgraph=depsgraph
            )
            try:
                vertices, faces = self._mesh_arrays(evaluated_data)
            finally:
                evaluated.to_mesh_clear()
            if not len(faces):
                raise ValueError(f"{operation} produced no surface")
            return _result(
                mesh,
                vertices,
                faces,
                operation,
                {
                    "requested": parameters,
                    "achieved_faces": len(faces),
                    "topology_changed": True,
                },
            )
        finally:
            if obj is not None:
                bpy.data.objects.remove(obj, do_unlink=True)
            if data.users == 0:
                bpy.data.meshes.remove(data)

    def _remove_components(self, mesh, parameters):
        from ..localization import component_regions

        regions = component_regions(mesh)
        selected = parameters["component_indices"]
        if any(i >= len(regions) for i in selected):
            raise ValueError("component index is outside the current mesh")
        removed_vertices = {
            i for component in selected for i in regions[component]["vertex_indices"]
        }
        removed_faces = {
            i for component in selected for i in regions[component]["face_indices"]
        }
        face_mask = np.ones(len(mesh.faces), dtype=bool)
        if removed_faces:
            face_mask[list(removed_faces)] = False
        faces = mesh.faces[face_mask]
        if not len(faces):
            raise ValueError("Cannot remove every surface component")
        keep = np.asarray(
            [i for i in range(len(mesh.vertices)) if i not in removed_vertices],
            dtype=np.int64,
        )
        mapping = np.full(len(mesh.vertices), -1, dtype=np.int64)
        mapping[keep] = np.arange(len(keep))
        return _result(
            mesh,
            mesh.vertices[keep],
            mapping[faces],
            "remove_components",
            {"removed_components": selected, "removed_faces": len(removed_faces)},
        )

    def _union_components(self, mesh):
        from ..localization import component_regions
        from .numpy_backend import NumpyBackend

        bpy, _ = _runtime()
        regions = [r for r in component_regions(mesh) if r["face_indices"]]
        if len(regions) > 64:
            raise ValueError(
                "Boolean union accepts at most 64 components per operation"
            )
        if len(regions) < 2:
            result = mesh.copy()
            result.metadata["topology_preserved"] = True
            return result
        objects = []
        meshes = []
        try:
            for index, region in enumerate(regions):
                used = np.asarray(region["vertex_indices"], dtype=np.int64)
                mapping = np.full(len(mesh.vertices), -1, dtype=np.int64)
                mapping[used] = np.arange(len(used))
                part = MeshData(
                    mesh.vertices[used], mapping[mesh.faces[region["face_indices"]]]
                )
                report = NumpyBackend().inspect_topology(part)
                if (
                    not report["is_closed"]
                    or not report["is_manifold"]
                    or report["is_orientable"] is not True
                ):
                    raise ValueError(
                        "Boolean union requires closed manifold orientable components"
                    )
                if _intersection_pairs(part.vertices, part.faces):
                    raise ValueError(
                        "Repair component self-intersections before Boolean union"
                    )
                part = NumpyBackend().apply(part, "orient", {})
                data = bpy.data.meshes.new(f"__mesh_repair_union_{index}")
                meshes.append(data)
                data.from_pydata(part.vertices.tolist(), [], part.faces.tolist())
                data.update()
                obj = bpy.data.objects.new(f"__mesh_repair_union_{index}", data)
                objects.append(obj)
                bpy.context.scene.collection.objects.link(obj)
            main = objects[0]
            for operand in objects[1:]:
                modifier = main.modifiers.new("Repair_Exact_Union", "BOOLEAN")
                modifier.operation = "UNION"
                modifier.solver = "EXACT"
                modifier.object = operand
                depsgraph = bpy.context.evaluated_depsgraph_get()
                evaluated = main.evaluated_get(depsgraph)
                data = bpy.data.meshes.new_from_object(evaluated, depsgraph=depsgraph)
                meshes.append(data)
                if not len(data.polygons):
                    raise ValueError("Boolean union produced an empty surface")
                main.modifiers.clear()
                main.data = data
            vertices, faces = self._mesh_arrays(main.data)
            return _result(
                mesh,
                vertices,
                faces,
                "union_components",
                {
                    "input_components": len(regions),
                    "solver": "EXACT",
                    "removed_unused_vertices": len(mesh.vertices)
                    - len(np.unique(mesh.faces)),
                    "topology_changed": True,
                },
            )
        finally:
            for obj in objects:
                bpy.data.objects.remove(obj, do_unlink=True)
            for data in meshes:
                if data.users == 0:
                    bpy.data.meshes.remove(data)
