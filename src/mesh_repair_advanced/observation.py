"""Deterministic multi-view Blender observations in an isolated temporary scene.

These images render actual geometry. They do not judge whether a repaired design
still matches user intent. Camera calibration is returned for cross-view analysis.
"""

from __future__ import annotations
import importlib
import itertools
import json
import math
from pathlib import Path
import uuid
import numpy as np
from .models import BackendUnavailable
from .localization import _bounds

VIEWS = {
    "front": (0, -1, 0),
    "back": (0, 1, 0),
    "left": (-1, 0, 0),
    "right": (1, 0, 0),
    "top": (0, 0, 1),
    "three_quarter": (1, -1, 0.65),
}


def _bpy():
    try:
        return importlib.import_module("bpy")
    except ImportError as exc:
        raise BackendUnavailable(
            "Multi-view observations run inside Blender Python"
        ) from exc


def observe_object(
    obj,
    output_dir,
    views=None,
    resolution=512,
    overlays=False,
    reference_bounds=None,
    samples=8,
):
    """Render one evaluated mesh to unique PNG files, leaving source state alone.

    reference_bounds is a world-coordinate {min,max} bounding box. Reuse the same
    box before/after for identical framing; geometry outside that box is flagged.
    Defect overlays highlight a bounded subset of diagnosed faces on a temporary
    mesh only. No source visibility, object data, camera, world, or render setting
    is changed. Images are stored in a new observation_UUID child directory.
    """
    bpy = _bpy()
    if obj is None or getattr(obj, "type", None) != "MESH":
        raise ValueError("Expected a Blender mesh object")
    if getattr(obj, "mode", None) != "OBJECT":
        raise ValueError("Switch the mesh to Object Mode before observation")
    views = list(VIEWS) if views is None else views
    if (
        not isinstance(views, list)
        or not 1 <= len(views) <= 6
        or any(not isinstance(v, str) or v not in VIEWS for v in views)
        or len(set(views)) != len(views)
    ):
        raise ValueError("views must be 1..6 distinct names: " + ", ".join(VIEWS))
    if type(resolution) is not int or not 32 <= resolution <= 1024:
        raise ValueError("resolution must be an integer in [32,1024]")
    if type(samples) is not int or not 1 <= samples <= 64:
        raise ValueError("samples must be an integer in [1,64]")
    if type(overlays) is not bool:
        raise ValueError("overlays must be boolean")
    if not isinstance(output_dir, (str, Path)) or not str(output_dir):
        raise ValueError("output_dir must be a non-empty local path")
    if "://" in str(output_dir):
        raise ValueError("output_dir must be a local directory")
    if reference_bounds is not None:
        _bounds(reference_bounds)
    source_scene = bpy.context.scene
    depsgraph = bpy.context.evaluated_depsgraph_get()
    evaluated = obj.evaluated_get(depsgraph)
    data = bpy.data.meshes.new_from_object(
        evaluated, preserve_all_data_layers=True, depsgraph=depsgraph
    )
    temporary_scene = None
    created_objects = []
    created_data = []
    extra_materials = []
    world = None
    folder = None
    try:
        if not len(data.vertices) or not len(data.polygons):
            raise ValueError("Object has no mesh surface")
        from mathutils import Vector

        world_matrix = evaluated.matrix_world.copy()
        points = np.asarray(
            [tuple(world_matrix @ v.co) for v in data.vertices], dtype=float
        )
        actual_bounds = {
            "min": points.min(axis=0).tolist(),
            "max": points.max(axis=0).tolist(),
        }
        lower, upper = _bounds(reference_bounds or actual_bounds)
        center = (lower + upper) / 2
        diagonal = float(np.linalg.norm(upper - lower))
        if not math.isfinite(diagonal) or diagonal <= 0:
            raise ValueError("Observation requires a finite non-zero extent")
        outside = bool(
            np.any(points.min(axis=0) < lower - diagonal * 1e-7)
            or np.any(points.max(axis=0) > upper + diagonal * 1e-7)
        )
        corners = np.asarray(list(itertools.product(*zip(lower, upper))), dtype=float)
        parent = Path(output_dir).expanduser().resolve()
        parent.mkdir(parents=True, exist_ok=True)
        folder = parent / ("observation_" + uuid.uuid4().hex)
        folder.mkdir()
        temporary_scene = bpy.data.scenes.new(
            "__mesh_repair_observation_" + uuid.uuid4().hex[:8]
        )
        copy = bpy.data.objects.new("__mesh_repair_observation_object", data)
        temporary_scene.collection.objects.link(copy)
        copy.matrix_world = world_matrix
        created_objects.append(copy)
        overlay_info = {
            "enabled": overlays,
            "highlighted_polygon_count": 0,
            "truncated": False,
        }
        if overlays:
            from .adapters.blender import from_object
            from .localization import locate_defects

            snapshot = from_object(obj, evaluated=True)
            localization = locate_defects(snapshot, backend="blender", limit=200)
            data.calc_loop_triangles()
            indices = set()
            for region in localization["regions"]:
                for index in region["face_indices"]:
                    if index < len(data.loop_triangles):
                        indices.add(data.loop_triangles[index].polygon_index)
            if indices:
                # Unmaterialed faces already point at slot zero. Appending the
                # overlay there would color every face on a bare STL or NPZ.
                if not data.materials:
                    base = bpy.data.materials.new("__mesh_repair_neutral")
                    extra_materials.append(base)
                    data.materials.append(base)
                material = bpy.data.materials.new("__mesh_repair_defect_overlay")
                extra_materials.append(material)
                material.use_nodes = True
                shader = material.node_tree.nodes.get("Principled BSDF")
                shader.inputs["Base Color"].default_value = (0.95, 0.025, 0.01, 1)
                shader.inputs["Roughness"].default_value = 0.6
                data.materials.append(material)
                slot = len(data.materials) - 1
                for index in indices:
                    data.polygons[index].material_index = slot
            overlay_info.update(
                {
                    "highlighted_polygon_count": len(indices),
                    "truncated": localization["regions_truncated"]
                    or any(r["truncated"] for r in localization["regions"]),
                    "limitations": localization["self_intersections"]["limitations"],
                }
            )
        scene = temporary_scene
        scene.render.engine = "CYCLES"
        scene.cycles.device = "CPU"
        scene.cycles.samples = samples
        # CPU rendering works in headless environments without a Metal device.
        scene.cycles.use_denoising = False
        scene.render.resolution_x = resolution
        scene.render.resolution_y = resolution
        scene.render.resolution_percentage = 100
        scene.render.image_settings.file_format = "PNG"
        scene.render.image_settings.color_mode = "RGBA"
        scene.render.film_transparent = False
        scene.unit_settings.system = source_scene.unit_settings.system
        scene.unit_settings.scale_length = source_scene.unit_settings.scale_length
        world = bpy.data.worlds.new("__mesh_repair_observation_world")
        world.use_nodes = True
        scene.world = world
        background = world.node_tree.nodes.get("Background")
        background.inputs["Color"].default_value = (0.12, 0.12, 0.12, 1)
        background.inputs["Strength"].default_value = 0.65
        for name, direction, power in [
            ("key", (-1, -1.5, 2), 18),
            ("fill", (1.5, -0.5, 1), 9),
            ("rim", (0, 1.5, 1.5), 14),
        ]:
            light_data = bpy.data.lights.new("__mesh_repair_" + name, "AREA")
            created_data.append(light_data)
            light_data.energy = diagonal * diagonal * power
            light_data.shape = "DISK"
            light_data.size = diagonal * 0.9
            light = bpy.data.objects.new("__mesh_repair_" + name, light_data)
            scene.collection.objects.link(light)
            created_objects.append(light)
            light.location = Vector(center + np.asarray(direction) * diagonal)
            light.rotation_euler = (
                (Vector(center) - light.location).to_track_quat("-Z", "Y").to_euler()
            )
        camera_data = bpy.data.cameras.new("__mesh_repair_observation_camera")
        created_data.append(camera_data)
        camera = bpy.data.objects.new("__mesh_repair_observation_camera", camera_data)
        scene.collection.objects.link(camera)
        created_objects.append(camera)
        scene.camera = camera
        camera_data.type = "ORTHO"
        camera_data.clip_start = max(diagonal * 0.001, 1e-6)
        camera_data.clip_end = diagonal * 20
        images = []
        for view in views:
            direction = np.asarray(VIEWS[view], dtype=float)
            direction /= np.linalg.norm(direction)
            camera.location = Vector(center + direction * diagonal * 3)
            camera.rotation_euler = (
                (Vector(center) - camera.location).to_track_quat("-Z", "Y").to_euler()
            )
            # Force a transform update before calculating common-frame spans.
            scene.view_layers[0].update()
            camera_to_world = camera.matrix_world.copy()
            world_to_camera = camera_to_world.inverted()
            projected = np.asarray(
                [tuple(world_to_camera @ Vector(c)) for c in corners]
            )
            camera_data.ortho_scale = max(
                float(np.ptp(projected[:, :2], axis=0).max()) * 1.18, diagonal * 0.05
            )
            filepath = folder / (view + ".png")
            scene.render.filepath = str(filepath)
            with bpy.context.temp_override(
                scene=scene, view_layer=scene.view_layers[0]
            ):
                bpy.ops.render.render(write_still=True, scene=scene.name)
            if not filepath.is_file() or filepath.stat().st_size < 20:
                raise RuntimeError(
                    "Blender did not create the expected observation image"
                )
            projection = camera.calc_matrix_camera(
                depsgraph, x=resolution, y=resolution, scale_x=1, scale_y=1
            )
            images.append(
                {
                    "view": view,
                    "path": str(filepath),
                    "width": resolution,
                    "height": resolution,
                    "camera": {
                        "type": "orthographic",
                        "camera_to_world": [list(row) for row in camera_to_world],
                        "world_to_camera": [list(row) for row in world_to_camera],
                        "projection_matrix": [list(row) for row in projection],
                        "ortho_scale": float(camera_data.ortho_scale),
                        "pixels_per_world_unit": resolution
                        / float(camera_data.ortho_scale),
                        "convention": "Blender camera: -Z forward, +Y up; image row origin top-left",
                    },
                }
            )
        report = {
            "schema_version": "1.0",
            "object_name": obj.name,
            "output_dir": str(folder),
            "images": images,
            "world_bounds": actual_bounds,
            "reference_bounds": {"min": lower.tolist(), "max": upper.tolist()},
            "geometry_outside_reference_bounds": outside,
            "overlays": overlay_info,
            "render_backend": "Cycles CPU",
            "samples": samples,
            "scene_scale_length": float(source_scene.unit_settings.scale_length),
            "limitations": [
                "Renders evaluate this object only, not assembly contacts or task intent.",
                "Materials are preserved on the observed copy; lighting is a standardized observation rig.",
                "Defect overlays are bounded samples, not a full geometric certificate.",
            ],
        }
        with (folder / "observation.json").open("x", encoding="utf-8") as stream:
            json.dump(report, stream, ensure_ascii=False, allow_nan=False, indent=2)
        return report
    except Exception as exc:
        if folder is not None:
            with (folder / "failed.json").open("x", encoding="utf-8") as stream:
                json.dump(
                    {
                        "status": "failed",
                        "error": type(exc).__name__,
                        "message": str(exc),
                    },
                    stream,
                )
        raise
    finally:
        for item in reversed(created_objects):
            if item.name in bpy.data.objects:
                bpy.data.objects.remove(item, do_unlink=True)
        if temporary_scene is not None and temporary_scene.name in bpy.data.scenes:
            bpy.data.scenes.remove(temporary_scene)
        if data.users == 0:
            bpy.data.meshes.remove(data)
        for item in created_data:
            if item.users == 0:
                collection = (
                    bpy.data.cameras
                    if isinstance(item, bpy.types.Camera)
                    else bpy.data.lights
                )
                collection.remove(item)
        if world is not None and world.users == 0:
            bpy.data.worlds.remove(world)
        for item in extra_materials:
            if item.users == 0:
                bpy.data.materials.remove(item)
