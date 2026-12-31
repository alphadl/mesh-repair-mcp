"""Run through Blender in background mode. Input files already passed the pinned GLB checks."""

import json
import math
from pathlib import Path
import sys

import bpy
from mathutils import Vector


def require(check, reason):
    if not check:
        raise ValueError(reason)


def render(path, output, camera):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    result = bpy.ops.import_scene.gltf(filepath=str(path))
    require(result == {"FINISHED"}, "glTF import failed")
    scene = bpy.context.scene
    meshes = [obj for obj in scene.objects if obj.type == "MESH"]
    require(len(meshes) == 1 and len(meshes[0].data.uv_layers) > 0, "missing textured mesh")
    obj = meshes[0]
    material = obj.active_material
    require(material and material.use_nodes, "missing material")
    nodes = material.node_tree.nodes
    bsdf, = [n for n in nodes if n.type == "BSDF_PRINCIPLED"]
    color, = bsdf.inputs["Base Color"].links
    require(color.from_node.type == "TEX_IMAGE", "base color is not a texture")
    image = color.from_node.image
    require(image and min(image.size) > 0, "base color did not load")
    textures = [n.image for n in nodes if n.type == "TEX_IMAGE"]
    require(len(textures) == 2 and all(t and min(t.size) > 0 for t in textures),
            "expected base color and metallic-roughness textures")

    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 4
    scene.cycles.seed = 17
    scene.cycles.use_animated_seed = False
    scene.cycles.use_adaptive_sampling = False
    scene.cycles.use_denoising = False
    scene.cycles.max_bounces = 1
    scene.render.film_transparent = True
    scene.render.resolution_x = scene.render.resolution_y = 192
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.image_settings.color_depth = "8"
    scene.render.dither_intensity = 0.0
    scene.view_settings.view_transform = "Standard"
    scene.world = bpy.data.worlds.new("Neutral")
    scene.world.use_nodes = True
    background = scene.world.node_tree.nodes.get("Background")
    background.inputs["Color"].default_value = (0.8, 0.8, 0.8, 1.0)
    background.inputs["Strength"].default_value = 0.6
    sun = bpy.data.lights.new("Key", type="SUN")
    sun.energy = 2.0
    light = bpy.data.objects.new("Key", sun)
    light.rotation_euler = Vector((-2, 3, -4)).to_track_quat("-Z", "Y").to_euler()
    scene.collection.objects.link(light)
    if camera is None:
        corners = [obj.matrix_world @ Vector(p) for p in obj.bound_box]
        midpoint = sum(corners, Vector((0, 0, 0))) / 8
        radius = max((p - midpoint).length for p in corners)
        require(math.isfinite(radius) and radius > 0, "degenerate bounds")
        camera = (midpoint[:], radius)
    center, radius = camera
    point = Vector(center)
    lens = bpy.data.cameras.new("Camera")
    lens.type = "ORTHO"
    lens.ortho_scale = 2.1 * radius
    lens.clip_start = 0.02 * radius
    lens.clip_end = 12 * radius
    view = bpy.data.objects.new("Camera", lens)
    scene.collection.objects.link(view)
    scene.camera = view
    view.location = point + Vector((1.2, -2.7, 1.1)).normalized() * (4 * radius)
    view.rotation_euler = (point - view.location).to_track_quat("-Z", "Y").to_euler()
    scene.render.filepath = str(output)
    bpy.ops.render.render(write_still=True)
    require(output.is_file(), "render file missing")
    return camera


if __name__ == "__main__":
    args = sys.argv[sys.argv.index("--") + 1:]
    for source, saved, folder in json.loads(Path(args[0]).read_text()):
        folder = Path(folder)
        folder.mkdir()
        pose = render(Path(source), folder / "source.png", None)
        render(Path(saved), folder / "saved.png", pose)
    print("MESH_RENDER_BLENDER", bpy.app.version_string)
