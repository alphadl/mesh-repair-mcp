"""Blender UI capture of an original procedural gear and a real add-on result.

Run only in the isolated test profile created by blender-preview.yml.
"""
from math import cos, pi, sin, radians
from pathlib import Path
import json
import sys
import subprocess
import traceback

import bpy
from bpy_extras.view3d_utils import location_3d_to_region_2d, region_2d_to_location_3d
from mathutils import Vector


OUT = Path(sys.argv[sys.argv.index("--") + 1])
prefs = bpy.context.preferences
prefs.view.show_splash = False
prefs.view.ui_scale = 1.28
prefs.system.use_region_overlap = False
# Use the built-in Face Orientation overlay with a muted front-face tint.
prefs.themes[0].view_3d.face_front = (0.13, 0.42, 0.83, 0.27)
prefs.themes[0].view_3d.face_back = (0.97, 0.17, 0.065, 0.90)
bpy.context.window_manager.mesh_repair_mcp_zh = False


def gear():
    n = 96
    teeth = (.82, .82, .88, .995, .995, .88, .82, .82)
    vertices, faces = [], []
    flips = []
    for i in range(n):
        a = 2 * pi * i / n
        outer = teeth[i % len(teeth)]
        # A ring, hub and slightly bevelled teeth, all in a single closed shell.
        profile = [(.29,.185),(.325,.225),(.42,.225),(.47,.14),(.68,.14),(.73,.19),
                   (outer-.035,.19),(outer,.155),(outer,-.155),(outer-.035,-.19),
                   (.73,-.19),(.68,-.14),(.47,-.14),(.42,-.225),(.325,-.225),(.29,-.185)]
        for r, z in profile:
            vertices.append((r*cos(a), r*sin(a), z))
    m = len(profile)
    for i in range(n):
        p, q = i*m, ((i+1) % n)*m
        for j in range(m):
            k = (j+1) % m
            ring = (p+j, p+k, q+k, q+j)
            if (9 <= i < 29 and j in (4,5,6)) or (51 <= i < 67 and 1 <= j <= 4):
                flips.append(len(faces))
                ring = tuple(reversed(ring))
            faces.append(ring)
    mesh = bpy.data.meshes.new("Gear")
    mesh.from_pydata(vertices, [], faces)
    mesh.update()
    obj = bpy.data.objects.new("Gear", mesh)
    bpy.context.scene.collection.objects.link(obj)
    obj.rotation_euler = (radians(35), radians(-16), radians(6))
    obj.color = (0.36, 0.58, 0.77, 1)
    bpy.context.view_layer.objects.active = obj
    bpy.context.view_layer.update()
    assert bpy.ops.mesh_repair_mcp.inspect() == {'FINISHED'}
    assert bpy.ops.mesh_repair_mcp.winding_copy() == {'FINISHED'}
    result = json.loads(bpy.context.window_manager.mesh_repair_mcp_snapshot)
    print("REAL RESULT", result, flush=True)
    assert result["before"]["flips"] == len(flips)
    assert result["after"]["winding_conflicts"] == result["after"]["flips"] == 0
    copy = bpy.data.objects[result["candidate"]]
    assert copy.hide_get() and copy.hide_render and copy.data != obj.data
    copy.hide_set(False)
    return obj, copy, result


def label(text, at, size, color):
    # Native scene text using Blender's built-in font. No compositing.
    curve = bpy.data.curves.new(text, 'FONT')
    curve.body = text
    curve.align_x, curve.align_y = 'CENTER', 'CENTER'
    curve.size = size
    obj = bpy.data.objects.new(text, curve)
    obj.location = at
    obj.color = (*color, 1)
    bpy.context.scene.collection.objects.link(obj)


def areas(window):
    area = next(a for a in window.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    ui = next(r for r in area.regions if r.type == 'UI')
    return area, region, ui


def stages():
    window = bpy.context.window_manager.windows[0]
    area, region, _ = areas(window)
    with bpy.context.temp_override(window=window, area=area, region=region):
        bpy.ops.screen.screen_full_area(use_hide_panels=True)
    yield 0.8
    area, region, ui = areas(window)
    with bpy.context.temp_override(window=window, area=area, region=region):
        for o in list(bpy.context.scene.objects):
            bpy.data.objects.remove(o, do_unlink=True)
        space = area.spaces.active
        space.show_region_ui = True
        space.show_region_toolbar = False
        space.show_region_header = False
        space.show_gizmo = False
        space.shading.type = 'SOLID'
        space.shading.color_type = 'OBJECT'
        space.shading.background_type = 'VIEWPORT'
        space.shading.background_color = (0.027, 0.038, 0.055)
        space.shading.show_cavity = True
        space.shading.cavity_type = 'BOTH'
        space.shading.show_object_outline = False
        overlay = space.overlay
        overlay.show_face_orientation = True
        for option in ('show_floor', 'show_axis_x', 'show_axis_y', 'show_axis_z',
                       'show_ortho_grid', 'show_cursor', 'show_text', 'show_outline_selected'):
            setattr(overlay, option, False)
        view = space.region_3d
        view.view_perspective = 'ORTHO'
        view.view_rotation = (1,0,0,0)
        view.view_location = (0,0,0)
        view.view_distance = 10
        source, candidate, result = gear()
        area.tag_redraw()
    yield 1.2
    area, region, ui = areas(window)
    with bpy.context.temp_override(window=window, area=area, region=region):
        ui.active_panel_category = "Mesh Repair"
        area.tag_redraw()
    yield 1.2
    area, region, ui = areas(window)
    with bpy.context.temp_override(window=window, area=area, region=region):
        print("REGIONS", [(r.type, r.width, r.height, r.x, r.y) for r in area.regions], flush=True)
        print("PANEL", ui.active_panel_category, flush=True)
        assert ui.active_panel_category == 'Mesh Repair' and ui.width > 100
        view = area.spaces.active.region_3d
        view.update()
        zero = Vector((0,0,0))
        p = location_3d_to_region_2d(region, view, zero)
        q = location_3d_to_region_2d(region, view, Vector((1,0,0)))
        unit = 1 / (q.x - p.x)
        w, h = min(ui.x - region.x, region.width), region.height
        def position(x, y):
            return region_2d_to_location_3d(region, view, (x*w, y*h), zero)
        radius = min(.205*w, .305*h) * unit
        for obj, x, key, title in [(source, .26, 'before', 'Original'),
                                    (candidate, .74, 'after', 'Review copy')]:
            obj.location = position(x, .5)
            obj.scale = (radius,)*3
            count = result[key]['winding_conflicts']
            label(title, position(x, .87), .062*h*unit, (.96,.98,1))
            label(f"{count} winding conflicts", position(x, .125), .045*h*unit, (.7,.82,.9))
        bpy.context.view_layer.update()
        area.tag_redraw()
    yield 2.0
    area, region, ui = areas(window)
    with bpy.context.temp_override(window=window, area=area, region=region):
        # The OpenGL readback can be blank under Mesa/Xvfb. Capture the
        # dedicated 1920 by 1080 X11 screen directly after the final redraw.
        subprocess.run(["import", "-silent", "-window", "root", "png24:" + str(OUT)], check=True)
        assert OUT.stat().st_size > 50_000, "Empty display capture"
        print("SCREENSHOT", OUT, OUT.stat().st_size, flush=True)
    yield 0.2


steps = stages()


def task():
    try:
        return next(steps)
    except StopIteration:
        pass
    except Exception:
        traceback.print_exc()
    bpy.ops.wm.quit_blender()
    return None


bpy.app.timers.register(task, first_interval=0.8)
