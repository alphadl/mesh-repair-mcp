"""Measure a Boolean difference and optionally render a UV/material transfer.

Run with a fresh Blender process, for example
blender -b --factory-startup --disable-autoexec --python-exit-code 1 \
    --python examples/visual_gallery/scene_cases.py -- pairs.json transfer-scene.png
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import numpy as np

if __name__ == "__main__":
    here = Path(__file__).resolve().parent
    sys.path[:0] = [str(here), str(here.parents[1] / "src")]

if __package__:
    from .blender_cases import run_in_blender, snapshot
else:
    from blender_cases import run_in_blender, snapshot

from mesh_repair_advanced import MeshData
from mesh_repair_advanced.runtime.scene_ops import (
    _world_mesh,
    combine_objects,
    inspect_interactions,
)


def cases(blender):
    return run_in_blender(blender, __file__)


def cube(name, location):
    import bpy

    bpy.ops.mesh.primitive_cube_add(size=2, location=location)
    obj = bpy.context.object
    obj.name = name
    return obj


def notch():
    import bpy

    center = (0.8, -0.85, 0.88)
    block = cube("ClosedCube", (0, 0, 0))
    cutter = cube("Cutter", center)
    bpy.context.view_layer.update()
    names = [block.name, cutter.name]
    contacts = inspect_interactions(names)
    left, right = _world_mesh(block), _world_mesh(cutter)
    before = MeshData(
        np.vstack((left.vertices, right.vertices)),
        np.vstack((left.faces, right.faces + len(left.vertices))),
    )
    params = dict(
        object_names=names, mode="difference", name="Notched", geometry_only=True
    )
    report = combine_objects(**params)
    candidate = bpy.data.objects[report["candidate_object"]]
    after = _world_mesh(candidate)
    # Color the three new interior walls, excluding surviving outer surfaces.
    triangles = after.vertices[after.faces]
    planes = np.asarray(center) - np.sign(center)
    interior = np.isclose(triangles, planes, atol=1e-6).all(axis=1).any(axis=1)
    polygons = len(candidate.data.polygons)
    if not (
        report["operation_completed"]
        and report["originals_preserved"]
        and report["diagnostics"]["is_closed"]
        and polygons == 9
        and interior.sum() == 6
        and contacts["pair_count"] == 1
        and contacts["pairs"][0]["surface_candidate_count"] == 15
    ):
        raise RuntimeError("Expected three new walls in a closed corner cut")
    return {
        "id": "notched-cube",
        "title": "Cut a corner from a solid",
        "tool": "blender_combine_objects",
        "operation": "difference",
        "summary": "Subtract the highlighted cutter from the block. The result shows the three new walls. Both operands remain in the scene.",
        "view": [3, -4, 2.7],
        "beforeLabel": "2 overlapping cubes",
        "afterLabel": f"{polygons} polygons",
        "before": snapshot(before, np.arange(len(before.faces)) >= len(left.faces)),
        "after": snapshot(after, interior),
        "recipe": {
            "operation": "blender_combine_objects",
            "parameters": params,
            "cube_size": 2,
            "cutter_center": center,
            "blender": bpy.app.version_string,
            "status": report["status"],
            "measurements": {
                "before": {
                    "surface_candidates": contacts["pairs"][0][
                        "surface_candidate_count"
                    ]
                },
                "after": {"polygons": polygons, "triangles": len(after.faces)},
            },
        },
    }


def transfer_pair():
    import bpy
    import bmesh
    from mesh_repair_advanced.runtime.attribute_transfer import transfer_attributes

    source = cube("AttributeSource", (4, 0, 0))
    uv = source.data.uv_layers.active
    uv.name = "SourceUV"
    for face in source.data.polygons:
        for index, value in zip(face.loop_indices, ((0, 0), (1, 0), (1, 1), (0, 1))):
            uv.data[index].uv = value
    for name, color in (
        ("Copper", (0.93, 0.22, 0.05, 1)),
        ("Teal", (0.01, 0.5, 0.46, 1)),
    ):
        mat = bpy.data.materials.new(name)
        mat.use_nodes = True
        graph = mat.node_tree
        coords = graph.nodes.new("ShaderNodeTexCoord")
        checker = graph.nodes.new("ShaderNodeTexChecker")
        checker.inputs["Scale"].default_value = 5
        checker.inputs["Color1"].default_value = color
        checker.inputs["Color2"].default_value = (0.89, 0.92, 0.88, 1)
        graph.links.new(coords.outputs["UV"], checker.inputs["Vector"])
        graph.links.new(
            checker.outputs["Color"],
            graph.nodes["Principled BSDF"].inputs["Base Color"],
        )
        source.data.materials.append(mat)
    for face in source.data.polygons:
        face.material_index = face.index % 2

    target = cube("RetopologyTarget", (4, 0, 0))
    mesh = target.data
    mesh.uv_layers.remove(mesh.uv_layers.active)
    bm = bmesh.new()
    try:
        bm.from_mesh(mesh)
        bmesh.ops.subdivide_edges(bm, edges=list(bm.edges), cuts=1, use_grid_fill=True)
        bm.to_mesh(mesh)
    finally:
        bm.free()
    bpy.context.view_layer.update()
    report = transfer_attributes(
        source, target, {"channels": ["uv", "materials"], "max_distance": 0.001}
    )
    if report["status"] == "failed":
        raise RuntimeError(report)
    transferred = bpy.data.objects[report["candidate_object"]]
    bpy.context.view_layer.update()
    if not (
        report["mapping"]["matched_corners"] == len(mesh.loops) == 96
        and not mesh.uv_layers
        and not mesh.materials
        and transferred.data.uv_layers.get("SourceUV") is not None
        and len(transferred.data.materials) == 2
        and _world_mesh(target).fingerprint() == _world_mesh(transferred).fingerprint()
    ):
        raise RuntimeError(
            "Expected a complete appearance transfer without moving the surface"
        )
    print("blender_transfer_attributes", report["status"], "96/96 corners mapped")
    return target, transferred


def render_transfer(path):
    import bpy
    from mesh_repair_advanced.observation import observe_object

    size = 512
    panels = []
    with TemporaryDirectory() as folder:
        for obj in transfer_pair():
            report = observe_object(
                obj, folder, views=["three_quarter"], resolution=size, samples=32
            )
            image = bpy.data.images.load(report["images"][0]["path"])
            panels.append(
                np.array(image.pixels[:], dtype=np.float32).reshape((size, size, 4))
            )
            bpy.data.images.remove(image)
    result = bpy.data.images.new("Attribute transfer", 2 * size, size, alpha=False)
    pixels = np.concatenate(panels, axis=1)
    result.pixels.foreach_set(pixels.ravel())
    result.filepath_raw = str(path.resolve())
    result.file_format = "PNG"
    result.save()


if __name__ == "__main__":
    import bpy

    if not bpy.app.background or "--" not in sys.argv:
        raise SystemExit("Use background mode and pass output paths after --.")
    args = [Path(p).resolve() for p in sys.argv[sys.argv.index("--") + 1 :]]
    if (
        len(args) not in (1, 2)
        or len(set(args)) != len(args)
        or any(p.exists() for p in args)
    ):
        raise SystemExit(
            "Provide a new JSON path and optionally a new transfer PNG path."
        )
    bpy.ops.wm.read_factory_settings(use_empty=True)
    item = notch()
    if len(args) == 2:
        render_transfer(args[1])
    with args[0].open("x", encoding="utf-8") as out:
        json.dump([item], out, allow_nan=False)
