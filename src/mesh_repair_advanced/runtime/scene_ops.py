"""Explicit cross-object geometry inspection and copy-only assembly operations.

All operands use evaluated world-space geometry. These operations do not infer
whether a contact is intentional, and never change original object visibility.
"""

from __future__ import annotations
import importlib
import math
import uuid
import numpy as np
from ..models import BackendUnavailable, MeshData


def _bpy():
    try:
        return importlib.import_module("bpy")
    except ImportError as exc:
        raise BackendUnavailable(
            "Assembly operations must run inside Blender Python"
        ) from exc


def _objects(object_names, *, optional=False):
    bpy = _bpy()
    if object_names is None and optional:
        object_names = [
            o.name
            for o in bpy.context.scene.objects
            if o.type == "MESH" and not o.hide_get()
        ]
    if (
        not isinstance(object_names, list)
        or not object_names
        or len(object_names) > 32
        or any(not isinstance(n, str) or not n for n in object_names)
        or len(set(object_names)) != len(object_names)
    ):
        raise ValueError("object_names must contain 1..32 distinct mesh object names")
    objects = []
    for name in object_names:
        obj = bpy.context.scene.objects.get(name)
        if obj is None or obj.type != "MESH":
            raise ValueError(f"No mesh object in current scene named {name!r}")
        if obj.mode != "OBJECT":
            raise ValueError(f"{name} must be in Object Mode")
        objects.append(obj)
    return objects


def _world_mesh(obj):
    bpy = _bpy()
    depsgraph = bpy.context.evaluated_depsgraph_get()
    evaluated = obj.evaluated_get(depsgraph)
    data = evaluated.to_mesh(preserve_all_data_layers=True, depsgraph=depsgraph)
    try:
        data.calc_loop_triangles()
        vertices = np.asarray([v.co[:] for v in data.vertices], dtype=float).reshape(
            (-1, 3)
        )
        faces = np.asarray(
            [t.vertices[:] for t in data.loop_triangles], dtype=np.int64
        ).reshape((-1, 3))
        matrix = np.asarray(evaluated.matrix_world, dtype=float)
        vertices = vertices @ matrix[:3, :3].T + matrix[:3, 3]
        if np.linalg.det(matrix[:3, :3]) < 0:
            faces = faces[:, [0, 2, 1]]
        return MeshData(
            vertices,
            faces,
            {"coordinate_space": "scene_world", "object_name": obj.name},
        )
    finally:
        evaluated.to_mesh_clear()


def _tree(mesh):
    from mathutils.bvhtree import BVHTree
    from mathutils import Vector

    return BVHTree.FromPolygons(
        [Vector(tuple(v)) for v in mesh.vertices],
        mesh.faces.tolist(),
        all_triangles=True,
        epsilon=0,
    )


def _inside(tree, point, diagonal):
    """Three floating-point ray parities; disagreement or boundary means unknown."""
    from mathutils import Vector

    answers = []
    epsilon = max(diagonal * 1e-7, 1e-9)
    for vector in ((1, 0.371, 0.529), (0.217, 1, 0.683), (0.479, 0.293, 1)):
        direction = Vector(vector).normalized()
        origin = Vector(point)
        hits = 0
        for _ in range(4096):
            location, _, _, distance = tree.ray_cast(origin, direction)
            if location is None:
                break
            if distance < epsilon and hits == 0:
                return None
            hits += 1
            origin = location + direction * epsilon
        else:
            return None
        answers.append(bool(hits % 2))
    return answers[0] if all(answer == answers[0] for answer in answers) else None


def inspect_interactions(object_names=None, limit=100):
    """Inspect cross-object surface contacts and approximate containment.

    Every evaluated triangle belongs to a different operand, so shared vertex
    indices are never excluded across objects. A BVH surface overlap cannot
    distinguish tangential contact from solid intersection. Containment is a
    limited ray-parity heuristic, not an exact nesting or collision certificate.
    """
    if type(limit) is not int or not 1 <= limit <= 1000:
        raise ValueError("limit must be an integer in [1,1000]")
    from ..backends.numpy_backend import NumpyBackend

    objects = _objects(object_names, optional=True)
    meshes = [_world_mesh(obj) for obj in objects]
    diagnostics = [NumpyBackend().inspect_topology(mesh) for mesh in meshes]
    bounds = [(mesh.vertices.min(axis=0), mesh.vertices.max(axis=0)) for mesh in meshes]
    trees = [_tree(mesh) if len(mesh.faces) <= 250000 else None for mesh in meshes]
    pairs = []
    total = len(objects) * (len(objects) - 1) // 2
    for first in range(len(objects)):
        for second in range(first + 1, len(objects)):
            if len(pairs) >= limit:
                break
            lower = np.maximum(bounds[first][0], bounds[second][0])
            upper = np.minimum(bounds[first][1], bounds[second][1])
            overlap = bool(np.all(lower <= upper))
            record = {
                "first": objects[first].name,
                "second": objects[second].name,
                "aabb_overlap": overlap,
                "surface_candidate_count": 0 if not overlap else None,
                "surface_candidates": [],
                "surface_candidates_truncated": False,
                "containment": None,
                "verified": not overlap,
            }
            if not overlap:
                record["relation"] = "separated_by_aabb"
            elif trees[first] is None or trees[second] is None:
                record.update(
                    relation="unknown",
                    reason="BVH inspection budget is 250000 triangles per object",
                    verified=False,
                )
            else:
                candidates = trees[first].overlap(trees[second])
                record.update(
                    surface_candidate_count=len(candidates),
                    surface_candidates=[list(p) for p in candidates[:limit]],
                    surface_candidates_truncated=len(candidates) > limit,
                    verified=False,
                )
                if candidates:
                    record["relation"] = "surface_contact_or_intersection_candidates"
                else:
                    record["relation"] = "no_surface_candidates_containment_unverified"
                    for inner, outer in ((first, second), (second, first)):
                        if (
                            not diagnostics[outer]["is_closed"]
                            or not diagnostics[outer]["is_manifold"]
                        ):
                            continue
                        if not np.all(
                            bounds[inner][0] >= bounds[outer][0]
                        ) or not np.all(bounds[inner][1] <= bounds[outer][1]):
                            continue
                        points = meshes[inner].vertices[
                            np.linspace(
                                0,
                                len(meshes[inner].vertices) - 1,
                                min(3, len(meshes[inner].vertices)),
                                dtype=int,
                            )
                        ]
                        diagonal = float(
                            np.linalg.norm(bounds[outer][1] - bounds[outer][0])
                        )
                        results = [
                            _inside(trees[outer], point, diagonal) for point in points
                        ]
                        if all(result is True for result in results):
                            record["relation"] = "possible_nested_component"
                            record["containment"] = {
                                "candidate_inner": objects[inner].name,
                                "candidate_outer": objects[outer].name,
                                "method": "three_ray_parity_on_sampled_vertices",
                                "verified": False,
                            }
                            break
            pairs.append(record)
    return {
        "schema_version": "1.0",
        "coordinate_space": "scene_world",
        "objects": [
            {
                "name": obj.name,
                "bounds": {"min": lower.tolist(), "max": upper.tolist()},
                "diagnostics": diagnostic,
            }
            for obj, (lower, upper), diagnostic in zip(objects, bounds, diagnostics)
        ],
        "pairs": pairs,
        "pair_count": total,
        "pairs_truncated": total > len(pairs),
        "limitations": [
            "AABB separation is conclusive only for that pair of world-space bounds.",
            "BVH overlaps are floating-point surface contact/intersection candidates, not solid-volume collision proofs.",
            "Containment uses sparse ray samples and may be unknown for disconnected, open or self-intersecting meshes.",
            "Whether parts should touch, move, merge or remain separate requires task intent.",
        ],
    }


def _schema(obj):
    data = obj.data
    return {
        "uv_layers": sorted(data.uv_layers.keys()),
        "attributes": sorted(
            (a.name, a.domain, a.data_type)
            for a in data.attributes
            if not a.name.startswith(".")
        ),
    }


def _geometry_only(obj):
    bpy = _bpy()
    old = obj.data
    data = bpy.data.meshes.new("__mesh_repair_geometry_only")
    data.from_pydata(
        [v.co[:] for v in old.vertices], [], [list(p.vertices) for p in old.polygons]
    )
    if old.materials:
        data.materials.append(old.materials[0])
    data.update()
    obj.data = data
    obj.vertex_groups.clear()
    if old.users == 0:
        bpy.data.meshes.remove(old)


def combine_objects(object_names, mode="join", name=None, geometry_only=False):
    """Create an evaluated assembly candidate while preserving every original.

    Join retains compatible material/UV channels but does not weld or perform a
    solid union. Boolean operand order is explicit, especially for difference.
    Booleans require closed, manifold, consistently outward operands with no BVH
    self-intersection candidates and explicit geometry_only=True. Their results
    drop UV/custom channels; material slots are not recovered correspondence.
    """
    bpy = _bpy()
    if mode not in ("join", "union", "difference", "intersection"):
        raise ValueError("mode must be join, union, difference or intersection")
    if type(geometry_only) is not bool:
        raise ValueError("geometry_only must be boolean")
    if name is not None and (not isinstance(name, str) or not name or len(name) > 128):
        raise ValueError("name must be a non-empty string at most128 characters")
    if name is not None and name in bpy.data.objects:
        raise ValueError("candidate name already exists; choose a new name")
    objects = _objects(object_names)
    if len(objects) < 2:
        raise ValueError("combine_objects requires at least two operands")
    if mode != "join" and not geometry_only:
        raise ValueError(
            "Boolean assembly requires geometry_only=True to accept attribute-mapping loss"
        )
    from ..backends.blender import BlenderBackend

    backend = BlenderBackend()
    if mode != "join":
        for obj in objects:
            report = backend.inspect(_world_mesh(obj))
            if (
                not report["is_closed"]
                or not report["is_manifold"]
                or not report["is_orientable"]
                or not report["winding_consistent"]
                or report.get("inward_components", 0)
                or report["self_intersection"]
            ):
                raise ValueError(
                    f"{obj.name} is not a closed healthy outward Boolean operand; diagnose and repair it first"
                )
    selected = list(bpy.context.selected_objects)
    active = bpy.context.view_layer.objects.active
    collection = None
    copies = []
    operand_data = []
    retained = None
    success = False
    depsgraph = bpy.context.evaluated_depsgraph_get()
    try:
        collection = bpy.data.collections.new(
            "MeshRepair_Assembly_" + uuid.uuid4().hex[:8]
        )
        bpy.context.scene.collection.children.link(collection)
        for original in objects:
            evaluated = original.evaluated_get(depsgraph)
            data = bpy.data.meshes.new_from_object(
                evaluated, preserve_all_data_layers=True, depsgraph=depsgraph
            )
            operand_data.append(data)
            data.transform(evaluated.matrix_world)
            if evaluated.matrix_world.determinant() < 0:
                bmesh = importlib.import_module("bmesh")
                bm = bmesh.new()
                try:
                    bm.from_mesh(data)
                    bmesh.ops.reverse_faces(bm, faces=list(bm.faces))
                    bm.to_mesh(data)
                finally:
                    bm.free()
            data.update()
            duplicate = original.copy()
            duplicate.data = data
            duplicate.parent = None
            from mathutils import Matrix

            duplicate.matrix_world = Matrix.Identity(4)
            duplicate.modifiers.clear()
            duplicate.constraints.clear()
            duplicate.animation_data_clear()
            duplicate.name = "__mesh_repair_operand_" + original.name
            collection.objects.link(duplicate)
            copies.append(duplicate)
        if (
            mode == "join"
            and not geometry_only
            and any(_schema(o) != _schema(copies[0]) for o in copies[1:])
        ):
            raise ValueError(
                "Operand UV/custom attribute schemas differ; join requires geometry_only=True or prior schema alignment"
            )
        bpy.context.view_layer.update()
        candidate = copies[0]
        context = {
            "active_object": candidate,
            "object": candidate,
            "selected_objects": copies,
            "selected_editable_objects": copies,
        }
        if mode == "join":
            with bpy.context.temp_override(**context):
                status = bpy.ops.object.join()
            if "FINISHED" not in status:
                raise RuntimeError("Blender join did not complete")
        else:
            operation = {
                "union": "UNION",
                "difference": "DIFFERENCE",
                "intersection": "INTERSECT",
            }[mode]
            for operand in copies[1:]:
                modifier = candidate.modifiers.new("__mesh_repair_boolean", "BOOLEAN")
                modifier.operation = operation
                modifier.solver = "EXACT"
                modifier.object = operand
                with bpy.context.temp_override(**context):
                    status = bpy.ops.object.modifier_apply(modifier=modifier.name)
                if "FINISHED" not in status:
                    raise RuntimeError("Blender Boolean did not complete")
        if not len(candidate.data.polygons):
            raise ValueError("Assembly result is empty; no candidate retained")
        if geometry_only:
            _geometry_only(candidate)
        candidate.name = name or "MeshRepair_" + mode.capitalize()
        candidate["repair_assembly_operation"] = mode
        candidate["repair_original_objects"] = ", ".join(object_names)
        report = backend.inspect(_world_mesh(candidate))
        retained = candidate
        success = True
        return {
            "schema_version": "1.0",
            "status": "needs_review",
            "operation_completed": True,
            "mode": mode,
            "candidate_object": candidate.name,
            "original_objects": list(object_names),
            "originals_preserved": True,
            "original_visibility_preserved": True,
            "attribute_loss": bool(geometry_only),
            "evaluated_geometry_baked": True,
            "coordinate_space": "scene_world",
            "diagnostics": report,
            "limitations": [
                "Join combines object data without welding or Boolean solid fusion."
                if mode == "join"
                else "Boolean Exact is used, but task semantics and attribute correspondence are not certified.",
                "The candidate is an evaluated pose snapshot; source modifiers and animations remain only on originals.",
                "BVH self-intersection coverage is limited; inspect candidate geometry and assembly intent.",
            ],
        }
    finally:
        for duplicate in copies:
            if duplicate == retained and success:
                continue
            try:
                if duplicate.name not in bpy.data.objects:
                    continue
                data = duplicate.data
                bpy.data.objects.remove(duplicate, do_unlink=True)
                if data.users == 0:
                    bpy.data.meshes.remove(data)
            except ReferenceError:
                continue
        for data in operand_data:
            try:
                if data.users == 0:
                    bpy.data.meshes.remove(data)
            except ReferenceError:
                pass
        if collection is not None and not success:
            bpy.data.collections.remove(collection)
        # Operators can change selection; restore it without changing visibility.
        for obj in list(bpy.context.selected_objects):
            try:
                obj.select_set(False)
            except RuntimeError:
                pass
        for obj in selected:
            try:
                if obj.name in bpy.context.view_layer.objects:
                    obj.select_set(True)
            except (ReferenceError, RuntimeError):
                pass
        try:
            bpy.context.view_layer.objects.active = (
                active
                if active is not None and active.name in bpy.context.view_layer.objects
                else None
            )
        except ReferenceError:
            bpy.context.view_layer.objects.active = None
