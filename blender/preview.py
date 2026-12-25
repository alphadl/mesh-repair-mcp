"""Capture the installed Blender extension in the workflow's disposable Xvfb session."""

import json
from math import cos, pi, radians, sin
import os
from pathlib import Path
import subprocess
import sys
import traceback

import bpy
from bpy_extras.view3d_utils import location_3d_to_region_2d, region_2d_to_location_3d
from mathutils import Vector
import numpy as np


def check(condition, message):
    if not condition:
        raise RuntimeError(message)


def session():
    # Never launch the timer or capture a desktop from a normal Blender session.
    root = os.environ.get('MESH_REPAIR_PREVIEW_ROOT')
    check(root and os.environ.get('DISPLAY', '').startswith(':') and
          os.environ.get('XAUTHORITY') and not bpy.data.filepath and not bpy.app.background,
          "Use the isolated blender-preview workflow")
    root = Path(root).resolve()
    for part in ('CONFIG', 'SCRIPTS', 'EXTENSIONS'):
        check(os.environ.get('BLENDER_USER_' + part) == str(root / part.lower()),
              "Missing disposable Blender profile")
    variant, = sys.argv[sys.argv.index('--') + 1:]
    check(variant in ('preview', 'cover'), "Unknown capture layout")
    path = root / 'capture' / (variant + '.png')
    check(not path.exists() and not path.with_suffix('.json').exists(), "Use a fresh directory")
    return path, variant == 'preview'


def fixture():
    """A closed, 12-tooth gear. Two patches of reversed quads break its winding."""
    n = 96
    teeth = (.82, .82, .88, .995, .995, .88, .82, .82)
    vertices, faces = [], []
    for i in range(n):
        angle = 2 * pi * i / n
        outer = teeth[i % len(teeth)]
        profile = [
            (.29, .185), (.325, .225), (.42, .225), (.47, .14), (.68, .14), (.73, .19),
            (outer - .035, .19), (outer, .155), (outer, -.155), (outer - .035, -.19),
            (.73, -.19), (.68, -.14), (.47, -.14), (.42, -.225), (.325, -.225), (.29, -.185),
        ]
        for radius, z in profile:
            vertices.append((radius * cos(angle), radius * sin(angle), z))
    m = len(profile)
    for i in range(n):
        p, q = i * m, ((i + 1) % n) * m
        for j in range(m):
            k = (j + 1) % m
            ring = (p + j, p + k, q + k, q + j)
            if (9 <= i < 29 and 4 <= j <= 6) or (51 <= i < 67 and 1 <= j <= 4):
                ring = tuple(reversed(ring))
            faces.append(ring)
    return vertices, faces


def gear(sidebar):
    vertices, faces = fixture()
    mesh = bpy.data.meshes.new("Gear")
    mesh.from_pydata(vertices, [], faces)
    mesh.update()
    source = bpy.data.objects.new("Gear", mesh)
    bpy.context.scene.collection.objects.link(source)
    source.rotation_euler = (radians(35), radians(-16), radians(6))
    source.color = (0.36, 0.58, 0.77, 1) if sidebar else (0.34, 0.73, 0.82, 1)
    bpy.context.view_layer.objects.active = source
    bpy.context.view_layer.update()
    original = [tuple(v.co) for v in mesh.vertices]
    check(bpy.ops.mesh_repair_mcp.inspect() == {'FINISHED'}, "Inspection failed")
    manager = bpy.context.window_manager
    inspection = json.loads(manager.mesh_repair_mcp_snapshot)['before']
    check(bpy.ops.mesh_repair_mcp.winding_copy() == {'FINISHED'}, "Copy failed")
    result = json.loads(manager.mesh_repair_mcp_snapshot)
    before, after = result['before'], result['after']
    print("Measured gear", before, after, flush=True)
    check(inspection == before and before['flips'] == 124 and before['winding_conflicts'] == 86,
          "Incorrect repair plan")
    check(before['faces'] == after['faces'] == 1536 and
          after['winding_conflicts'] == after['flips'] == 0 and
          after['self_intersections'] == 'unchecked', "Unexpected copy measurements")
    check(source.data == mesh and original == [tuple(v.co) for v in mesh.vertices]
          and faces == [tuple(p.vertices) for p in mesh.polygons], "Source geometry changed")
    copy = bpy.data.objects[result['candidate']]
    check(copy.hide_get() and copy.hide_render and copy.data != mesh, "Unsafe candidate")
    copy.hide_set(False)
    return source, copy, result


def label(text, at, size, color):
    curve = bpy.data.curves.new(text, 'FONT')
    curve.body = text
    curve.align_x = curve.align_y = 'CENTER'
    curve.size = size
    obj = bpy.data.objects.new(text, curve)
    obj.location = at
    obj.color = (*color, 1)
    bpy.context.scene.collection.objects.link(obj)


def layout(area, region, ui, sidebar, source, copy, result):
    view = area.spaces.active.region_3d
    view.update()
    zero = Vector((0, 0, 0))
    p = location_3d_to_region_2d(region, view, zero)
    q = location_3d_to_region_2d(region, view, Vector((1, 0, 0)))
    unit = 1 / (q.x - p.x)
    w = min(ui.x - region.x, region.width) if sidebar else region.width
    h = region.height

    def position(x, y):
        return region_2d_to_location_3d(region, view, (x * w, y * h), zero)

    radius = (min(.205 * w, .305 * h) if sidebar else min(.214 * w, .356 * h)) * unit
    if not sidebar:
        label("Mesh Repair MCP", position(.5, .887), .118 * h * unit, (1., 1., 1.))
    for obj, x, key, title in ((source, .26, 'before', 'Original'),
                              (copy, .74, 'after', 'Review copy')):
        obj.location = position(x, .5 if sidebar else .475)
        obj.scale = (radius,) * 3
        count = result[key]['winding_conflicts']
        if sidebar:
            label(title, position(x, .87), .062 * h * unit, (.96, .98, 1))
        color = (.95, .94, .95) if count else (.35, 1., .76)
        label(f"{count} winding conflicts", position(x, .125 if sidebar else .095),
              (.045 if sidebar else .059) * h * unit, color)
    bpy.context.view_layer.update()
    area.tag_redraw()


def areas(window):
    area = next(a for a in window.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    ui = next(r for r in area.regions if r.type == 'UI')
    return area, region, ui


def capture(path, result):
    # The OpenGL readback can be blank under Mesa. Read the isolated X display.
    subprocess.run(['import', '-silent', '-window', 'root', 'png24:' + str(path)],
                   timeout=25, check=True)
    size = subprocess.check_output(['identify', '-format', '%wx%h', str(path)], timeout=10)
    check(size == b'1920x1080', "Unexpected capture size")
    rgb = subprocess.check_output(['convert', str(path), '-depth', '8', 'rgb:-'], timeout=15)
    pixels = np.frombuffer(rgb, dtype=np.uint8).reshape(1080, 1920, 3)
    r, g, b = pixels[180:900].astype(np.float32).transpose(2, 0, 1) / 255
    # Catch blank frames, missing gears and stale overlays in either layout.
    red = (r > .5) & (r > g + .25) & (r > b + .25)
    blue = (b > r + .09) & (g > r + .07) & (b > .3)
    check(red[:, :960].sum() > 2000 and red[:, 960:].sum() < 500,
          "Expected reversed faces on the original only")
    check(min(blue[:, :960].sum(), blue[:, 960:].sum()) > 20000,
          "Could not see both gears")
    result.update(blender=bpy.app.version_string, image=path.name)
    print("Checked preview", json.dumps(result), flush=True)
    # A timer exception alone does not guarantee a nonzero Blender exit code.
    # Only a fully checked image gets the completion record required by CI.
    with path.with_suffix('.json').open('x', encoding='utf-8') as out:
        json.dump(result, out, indent=2, allow_nan=False)


def configure(sidebar):
    # Set UI preferences before the first redraw, separately from the fullscreen operator.
    prefs = bpy.context.preferences
    prefs.view.show_splash = False
    prefs.view.ui_scale = 1.28
    prefs.system.use_region_overlap = False
    theme = prefs.themes[0].view_3d
    theme.face_front = (.13, .42, .83, .27) if sidebar else (.065, .64, .74, .19)
    theme.face_back = (.97, .17, .065, .90)
    bpy.context.window_manager.mesh_repair_mcp_zh = False


def stages(path, sidebar):
    window = bpy.context.window_manager.windows[0]
    area, region, _ = areas(window)
    with bpy.context.temp_override(window=window, area=area, region=region):
        bpy.ops.screen.screen_full_area(use_hide_panels=True)
    yield .8
    area, region, _ = areas(window)
    with bpy.context.temp_override(window=window, area=area, region=region):
        for obj in list(bpy.context.scene.objects):
            obj.hide_set(True)
        space = area.spaces.active
        space.show_region_ui = sidebar
        space.show_region_toolbar = space.show_region_header = space.show_gizmo = False
        space.shading.type = 'SOLID'
        space.shading.color_type = 'OBJECT'
        space.shading.background_type = 'VIEWPORT'
        space.shading.background_color = (.027, .038, .055) if sidebar else (.008, .024, .040)
        space.shading.show_cavity = True
        space.shading.cavity_type = 'BOTH'
        space.shading.show_object_outline = False
        overlay = space.overlay
        overlay.show_object_origins = False
        overlay.show_face_orientation = True
        for option in ('show_floor', 'show_axis_x', 'show_axis_y', 'show_axis_z',
                       'show_ortho_grid', 'show_cursor', 'show_text', 'show_outline_selected'):
            setattr(overlay, option, False)
        view = space.region_3d
        view.view_perspective = 'ORTHO'
        view.view_rotation = (1, 0, 0, 0)
        view.view_location = (0, 0, 0)
        view.view_distance = 10
        source, copy, result = gear(sidebar)
        area.tag_redraw()
    yield 1.2
    area, region, ui = areas(window)
    with bpy.context.temp_override(window=window, area=area, region=region):
        if sidebar:
            ui.active_panel_category = "Mesh Repair"
        area.tag_redraw()
    yield 1.2
    area, region, ui = areas(window)
    with bpy.context.temp_override(window=window, area=area, region=region):
        check(area.spaces.active.show_region_ui == sidebar, "Unexpected sidebar state")
        if sidebar:
            check(ui.active_panel_category == "Mesh Repair" and ui.width > 100, "Missing panel")
        layout(area, region, ui, sidebar, source, copy, result)
    yield 2.0
    capture(path, result)
    yield .2


def main():
    path, sidebar = session()
    print("Preparing", path.name, flush=True)
    configure(sidebar)
    steps = stages(path, sidebar)

    def task():
        try:
            return next(steps)
        except StopIteration:
            pass
        except Exception:
            traceback.print_exc()
        bpy.ops.wm.quit_blender()
        return None

    bpy.app.timers.register(task, first_interval=.8)


if __name__ == '__main__':
    main()
