"""Copy-on-write Blender scene bridge with explicit attribute-loss boundaries.

Coordinates are object-local throughout; parent/world transforms are copied,
never baked implicitly. Import and use these functions inside Blender Python.
"""

from __future__ import annotations

import hashlib
import importlib
from typing import Any

import numpy as np

from ..models import BackendUnavailable, MeshData


def _bpy():
    try:
        return importlib.import_module("bpy")
    except ImportError as exc:
        raise BackendUnavailable(
            "Blender scene adapter must run inside Blender Python (bpy)."
        ) from exc


def _require_mesh_object(obj):
    if obj is None or getattr(obj, "type", None) != "MESH":
        raise ValueError("Expected a Blender mesh object")
    if obj.mode != "OBJECT":
        raise ValueError(
            "Switch this object to Object Mode before reading/applying a repair"
        )


def _arrays(data):
    data.calc_loop_triangles()
    vertices = np.asarray([v.co[:] for v in data.vertices], dtype=np.float64).reshape(
        (-1, 3)
    )
    faces = np.asarray(
        [t.vertices[:] for t in data.loop_triangles], dtype=np.int64
    ).reshape((-1, 3))
    return vertices, faces


def _hash(data):
    vertices, faces = _arrays(data)
    digest = hashlib.sha256()
    digest.update(vertices.tobytes())
    digest.update(faces.tobytes())
    return digest.hexdigest()


def from_object(obj, *, evaluated: bool = False) -> MeshData:
    """Snapshot base or evaluated mesh, retaining provenance for safe writeback.

    ``evaluated=True`` includes modifiers. Its repaired copy is baked: the copy's
    modifiers are removed on writeback, preventing a second evaluation.
    """
    bpy = _bpy()
    _require_mesh_object(obj)
    if not isinstance(evaluated, bool):
        raise ValueError("evaluated must be boolean")
    base_hash = _hash(obj.data)
    evaluated_obj = None
    if evaluated:
        depsgraph = bpy.context.evaluated_depsgraph_get()
        evaluated_obj = obj.evaluated_get(depsgraph)
        data = evaluated_obj.to_mesh(preserve_all_data_layers=True, depsgraph=depsgraph)
    else:
        data = obj.data
    try:
        vertices, faces = _arrays(data)
        if not len(vertices) or not len(faces):
            raise ValueError("Object has no triangle mesh geometry")
        return MeshData(
            vertices=vertices,
            faces=faces,
            metadata={
                "blender_source": {
                    "object_name": obj.name,
                    "data_name": obj.data.name,
                    "base_geometry_hash": base_hash,
                    "snapshot_geometry_hash": _hash(data),
                    "evaluated": evaluated,
                    "coordinate_space": "object_local",
                    "matrix_world": [list(row) for row in obj.matrix_world],
                    "scene_scale_length": float(
                        bpy.context.scene.unit_settings.scale_length
                    ),
                    "uv_layers": list(data.uv_layers.keys()),
                    "materials": [m.name if m else None for m in data.materials],
                },
            },
        )
    finally:
        if evaluated_obj is not None:
            evaluated_obj.to_mesh_clear()


def _polygon_flips(data, repaired):
    """Return polygon IDs to flip, or None if original corner data cannot map."""
    _, reference = _arrays(data)
    if (
        len(data.vertices) != len(repaired.vertices)
        or reference.shape != repaired.faces.shape
    ):
        return None
    from ..correspondence import polygon_flips

    return polygon_flips(
        reference, repaired.faces, (tri.polygon_index for tri in data.loop_triangles)
    )


def apply_to_object(
    original,
    repaired: MeshData,
    *,
    name: str | None = None,
    geometry_only: bool = False,
):
    """Create a repaired object; never change original geometry or visibility.

    UVs, material assignments and polygon attributes survive coordinate-only
    changes and consistent polygon flips. If connectivity/indexing changes,
    explicit ``geometry_only=True`` is required; corner/vertex attributes and
    vertex groups are then dropped. Evaluated input is baked on the copy.
    """
    bpy = _bpy()
    _require_mesh_object(original)
    if not isinstance(repaired, MeshData):
        raise TypeError("repaired must be MeshData")
    # Arrays are mutable: validate again at the native scene-write boundary.
    repaired = MeshData(repaired.vertices, repaired.faces, repaired.metadata)
    if not isinstance(geometry_only, bool):
        raise ValueError("geometry_only must be boolean")
    provenance = repaired.metadata.get("blender_source")
    if (
        not provenance
        or provenance.get("object_name") != original.name
        or provenance.get("data_name") != original.data.name
    ):
        raise ValueError(
            "Repair has no matching Blender source provenance; use from_object first"
        )
    if provenance.get("base_geometry_hash") != _hash(original.data):
        raise ValueError(
            "Source mesh changed after the repair snapshot; inspect and repair again"
        )
    evaluated = provenance.get("evaluated", False)
    baked = None
    if evaluated:
        depsgraph = bpy.context.evaluated_depsgraph_get()
        evaluated_obj = original.evaluated_get(depsgraph)
        baked = bpy.data.meshes.new_from_object(
            evaluated_obj, preserve_all_data_layers=True, depsgraph=depsgraph
        )
        source_data = baked
    else:
        source_data = original.data
    duplicate = None
    data = None
    try:
        if provenance.get("snapshot_geometry_hash") != _hash(source_data):
            raise ValueError(
                "Evaluated mesh changed after the repair snapshot; inspect and repair again"
            )
        source_vertices, _ = _arrays(source_data)
        if source_data.shape_keys is not None and not np.array_equal(
            source_vertices, repaired.vertices
        ):
            raise ValueError(
                "Coordinate repair on a shape-key mesh requires evaluated=True to bake shape keys first"
            )
        mapping_lost = (
            repaired.metadata.get("topology_preserved") is False
            or repaired.metadata.get("source_topology_preserved") is False
        )
        flips = None if mapping_lost else _polygon_flips(source_data, repaired)
        if flips is None and not geometry_only:
            raise ValueError(
                "Repair changed vertex indexing or polygon connectivity; pass geometry_only=True to accept attribute loss"
            )
        if flips is None:
            data = bpy.data.meshes.new((name or original.name + "_Repaired") + "_Mesh")
            data.from_pydata(repaired.vertices.tolist(), [], repaired.faces.tolist())
            # Keep named material slots, but material-to-face/UV correspondence
            # is unknown after remeshing. Every new face uses the first slot.
            for material in source_data.materials:
                data.materials.append(material)
        else:
            data = source_data.copy()
            data.vertices.foreach_set(
                "co", np.asarray(repaired.vertices, dtype=np.float64).ravel()
            )
            if flips:
                bmesh = importlib.import_module("bmesh")
                bm = bmesh.new()
                try:
                    bm.from_mesh(data)
                    bm.faces.ensure_lookup_table()
                    bmesh.ops.reverse_faces(bm, faces=[bm.faces[i] for i in flips])
                    bm.to_mesh(data)
                finally:
                    bm.free()
        data.update()
        duplicate = original.copy()
        duplicate.data = data
        duplicate.name = name or original.name + "_Repaired"
        if evaluated:
            duplicate.modifiers.clear()
        if flips is None:
            duplicate.vertex_groups.clear()
        duplicate["repair_source"] = original.name
        duplicate["repair_attribute_loss"] = flips is None
        duplicate["repair_evaluated_baked"] = bool(evaluated)
        for collection in original.users_collection:
            collection.objects.link(duplicate)
        if not original.users_collection:
            bpy.context.scene.collection.objects.link(duplicate)
        return duplicate
    except Exception:
        if duplicate is not None:
            bpy.data.objects.remove(duplicate, do_unlink=True)
        if data is not None and data.users == 0:
            bpy.data.meshes.remove(data)
        raise
    finally:
        if baked is not None and baked.users == 0:
            bpy.data.meshes.remove(baked)


def repair_object(
    obj,
    *,
    policy=None,
    evaluated=False,
    geometry_only=False,
    name=None,
    accept_needs_review=False,
):
    """Run the bounded default strategy and return ``(copy, RepairResult)``.

    Automatic scene writeback only accepts a geometry-verified result unless
    ``accept_needs_review=True`` explicitly accepts an unverified candidate. Use the
    lower-level snapshot/session/apply API to review ``needs_review`` results.
    ``geometry_only`` only governs writeback; it does not grant policy permission
    for topology-changing operations.
    """
    from .. import RepairSession, RepairPolicy

    if policy is None:
        policy = RepairPolicy.for_profile("surface")
    session = RepairSession(
        from_object(obj, evaluated=evaluated), backend="blender", policy=policy
    )
    result = session.repair()
    status = result.to_dict().get("status")
    if status != "ready" and not (status == "needs_review" and accept_needs_review):
        raise ValueError(
            "Repair needs review before writeback; inspect the RepairSession result, or set accept_needs_review=True explicitly"
        )
    return apply_to_object(
        obj, result.mesh, name=name, geometry_only=geometry_only
    ), result
