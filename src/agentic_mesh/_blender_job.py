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


def copy_object(original, request):
    data = original.data
    before = snapshot(original)
    points, triangles = request["points"], request["triangles"]
    if request["geometry_only"]:
        mesh = bpy.data.meshes.new("Reviewed triangles")
        mesh.from_pydata(points, [], triangles)
        mesh.update()
        obj = bpy.data.objects.new(original.name + "_candidate", mesh)
        bpy.context.collection.objects.link(obj)
        obj.matrix_world = original.matrix_world.copy()
        return obj
    if points != before["points"] or len(triangles) != len(before["triangles"]):
        raise ValueError(
            "Vertex or face correspondence changed. Use a separate geometry-only copy after review."
        )
    obj = original.copy()
    obj.data = data.copy()
    obj.name = original.name + "_candidate"
    bpy.context.collection.objects.link(obj)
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
    evidence = corner_evidence(data)
    for face, old, new in zip(obj.data.polygons, before["triangles"], triangles):
        if old == new:
            continue
        if len(set(old)) != 3 or set(old) != set(new):
            raise ValueError("Candidate no longer corresponds to source polygons")
        face.flip()
    obj.data.update()
    if corner_evidence(obj.data) != evidence:
        raise ValueError(
            "Winding edit changed a corner UV, smoothing flag or material assignment"
        )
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
    return dict(
        object_name=name,
        uv_layers=list(saved.data.uv_layers.keys()),
        materials=[m.name if m else None for m in saved.data.materials],
        **snapshot(saved),
    )


if __name__ == "__main__":
    job, reply = sys.argv[sys.argv.index("--") + 1 :]
    try:
        response = execute(json.loads(Path(job).read_text()))
    except Exception as exc:
        response = {"error": str(exc)}
    Path(reply).write_text(json.dumps(response, allow_nan=False))
