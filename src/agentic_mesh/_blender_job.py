"""Executed by Blender's own interpreter, with no site packages from the host."""

import json
from pathlib import Path
import sys

import bpy


def snapshot(obj):
    data = obj.data
    data.calc_loop_triangles()
    return dict(
        points=[list(v.co) for v in data.vertices],
        triangles=[list(t.vertices) for t in data.loop_triangles],
    )


def corner_evidence(data):
    return [
        (
            p.material_index,
            p.use_smooth,
            {
                data.loops[i].vertex_index: tuple(
                    tuple(layer.data[i].uv) for layer in data.uv_layers
                )
                for i in p.loop_indices
            },
        )
        for p in data.polygons
    ]


def link_beside_source(original, candidate):
    """Keep both objects in the same collections, including secondary scenes."""
    if not original.users_scene:
        raise ValueError("Source object does not belong to a scene")
    for collection in original.users_collection:
        if not collection.is_editable:
            raise ValueError("Cannot add a candidate to a read-only source collection")
        collection.objects.link(candidate)


def slot_bindings(obj):
    """Blender can override a mesh's material slot on an individual object."""
    return [(slot.link, slot.material) for slot in obj.material_slots]


def copy_object(original, request):
    data = original.data
    before = snapshot(original)
    points, triangles = request["points"], request["triangles"]
    if request["geometry_only"]:
        mesh = bpy.data.meshes.new("Reviewed triangles")
        mesh.from_pydata(points, [], triangles)
        mesh.update()
        obj = bpy.data.objects.new(original.name + "_candidate", mesh)
        link_beside_source(original, obj)
        obj.matrix_world = original.matrix_world.copy()
        return obj
    if points != before["points"] or len(triangles) != len(before["triangles"]):
        raise ValueError(
            "Vertex or face correspondence changed. Use a separate geometry-only copy after review."
        )
    obj = original.copy()
    obj.data = data.copy()
    obj.name = original.name + "_candidate"
    link_beside_source(original, obj)
    if triangles == before["triangles"]:
        return obj
    if data.has_custom_normals or data.shape_keys or len(original.modifiers):
        raise ValueError(
            "Orientation writeback on custom normals, shape keys or modifiers requires review."
        )
    if any(len(p.vertices) != 3 for p in data.polygons):
        raise ValueError(
            "Changed winding requires a triangulated source for corner correspondence."
        )
    supported = set(data.uv_layers.keys())
    for attr in data.attributes:
        if (
            attr.domain == "CORNER"
            and not attr.is_internal
            and attr.name not in supported
        ):
            raise ValueError(
                "Cannot verify corner attribute during a winding edit: " + attr.name
            )
    for face, old, new in zip(obj.data.polygons, before["triangles"], triangles):
        if old == new:
            continue
        if len(set(old)) != 3 or set(old) != set(new):
            raise ValueError("Candidate no longer corresponds to source polygons")
        face.flip()
    obj.data.update()
    return obj


def execute(request):
    bpy.ops.wm.open_mainfile(
        filepath=request["blend_file"], load_ui=False, use_scripts=False
    )
    original = bpy.data.objects.get(request["object_name"])
    if original is None or original.type != "MESH":
        raise ValueError("Select a named mesh object from the scene")
    if request["action"] == "read":
        return snapshot(original)
    obj = copy_object(original, request)
    name = obj.name
    destination = request["destination"]
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(
        filepath=destination, check_existing=False, relative_remap=True
    )
    bpy.ops.wm.open_mainfile(filepath=destination, load_ui=False, use_scripts=False)
    saved = bpy.data.objects[name]
    source = bpy.data.objects[request["object_name"]]
    if (
        set(saved.users_collection) != set(source.users_collection)
        or not source.users_scene
    ):
        raise ValueError(
            "Saved candidate did not retain the source object's collection membership"
        )
    if not request["geometry_only"]:
        if slot_bindings(saved) != slot_bindings(source):
            raise ValueError("Saved candidate changed an effective material slot")
        if list(saved.data.uv_layers.keys()) != list(source.data.uv_layers.keys()):
            raise ValueError("Saved candidate changed UV layer names")
        if corner_evidence(source.data) != corner_evidence(saved.data):
            raise ValueError(
                "Saved candidate changed a corner UV, smoothing flag or material assignment"
            )
    return dict(
        object_name=name,
        uv_layers=list(saved.data.uv_layers.keys()),
        materials=[
            material.name if material else None for _, material in slot_bindings(saved)
        ],
        scenes=sorted(scene.name for scene in saved.users_scene),
        **snapshot(saved),
    )


if __name__ == "__main__":
    job, reply = sys.argv[sys.argv.index("--") + 1 :]
    try:
        response = execute(json.loads(Path(job).read_text()))
    except Exception as exc:
        response = {"error": str(exc)}
    Path(reply).write_text(json.dumps(response, allow_nan=False))
