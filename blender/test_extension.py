"""Run in a clean Blender profile with the built, installed extension enabled."""

import json
from pathlib import Path
import tempfile

import bpy
from bl_ext.user_default.mesh_repair_mcp import geometry


def check(condition, msg):
    if not condition:
        raise AssertionError(msg)


def fixture(name, faces, points=None):
    data = bpy.data.meshes.new(name)
    data.from_pydata(points or [(0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1)], [], faces)
    data.update()
    obj = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(obj)
    activate(obj)
    return obj


def activate(obj):
    bpy.context.view_layer.objects.active = obj
    bpy.context.view_layer.update()


def inspect(obj):
    activate(obj)
    check(bpy.ops.mesh_repair_mcp.inspect() == {'FINISHED'}, "Inspection failed")
    return json.loads(bpy.context.window_manager.mesh_repair_mcp_snapshot)["before"]


def snapshot(obj):
    mesh = obj.data
    return ([tuple(v.co) for v in mesh.vertices],
            [(tuple(p.vertices), p.material_index, p.use_smooth) for p in mesh.polygons],
            [[tuple(uv.vector) for uv in layer.uv] for layer in mesh.uv_layers],
            [tuple(row) for row in obj.matrix_world])


def blocked(obj):
    activate(obj)
    state = snapshot(obj)
    counts = len(bpy.data.objects), len(bpy.data.meshes)
    check(bpy.ops.mesh_repair_mcp.winding_copy() == {'CANCELLED'}, "Expected refusal: " + obj.name)
    check(counts == (len(bpy.data.objects), len(bpy.data.meshes)), "Data block leak")
    check(snapshot(obj) == state, "Blocked edit touched source")


def repaired(obj):
    activate(obj)
    source = snapshot(obj)
    check(bpy.ops.mesh_repair_mcp.winding_copy() == {'FINISHED'}, "Expected a candidate")
    result = json.loads(bpy.context.window_manager.mesh_repair_mcp_snapshot)
    copy = bpy.data.objects[result['candidate']]
    check(copy.data != obj.data and copy.hide_render and copy.hide_get(), "Unsafe candidate")
    check(source == snapshot(obj), "Original changed")
    check(result["after"]["winding_conflicts"] == 0 and result["after"]["flips"] == 0,
          "Candidate failed winding recheck")
    check(result["after"]["self_intersections"] == "unchecked", "Overstated verification")
    return copy


# Positive signed volume with one incorrectly oriented face.
OUTWARD = [(0, 2, 1), (0, 1, 3), (1, 2, 3), (2, 0, 3)]
DAMAGED = [(0, 1, 2)] + OUTWARD[1:]
obj = fixture("Private name", DAMAGED)
obj.location = (2, 3, -4)
obj.data.materials.append(bpy.data.materials.new("First"))
obj.data.materials.append(bpy.data.materials.new("Second"))
obj.data.polygons[0].material_index = 1
obj.data.polygons[0].use_smooth = True
uvs = obj.data.uv_layers.new(name="Corners")
for i, uv in enumerate(uvs.uv):
    uv.vector = (i / 16, (15 - i) / 16)
mirror = obj.copy()
bpy.context.scene.collection.objects.link(mirror)
mirror.name = "Mirrored instance"
mirror.scale.x = -1
bpy.context.view_layer.update()
before = snapshot(obj)
mirrored = snapshot(mirror)
stats = inspect(obj)
check(stats["winding_conflicts"] == 3 and stats["flips"] == 1, "Wrong repair plan")
copy = repaired(obj)
check(mirror.data == obj.data and mirrored == snapshot(mirror), "Shared data changed")
check(copy.data.polygons[0].material_index == 1 and copy.data.polygons[0].use_smooth,
      "Lost material or smoothing")
check(inspect(mirror)["mirrored"], "Missed mirrored transform")
blocked(mirror)
blocked(copy)

# The documented one-face cube example also exercises quads and UV seams.
bpy.ops.mesh.primitive_cube_add(size=2)
cube = bpy.context.object
cube.data.polygons[0].flip()
cube.data.update()
cube_stats = inspect(cube)
check(cube_stats["winding_conflicts"] == 4 and cube_stats["flips"] == 1,
      "Wrong cube repair plan")
repaired(cube)
bpy.ops.object.mode_set(mode='EDIT')
check(not bpy.ops.mesh_repair_mcp.winding_copy.poll(), "Edit Mode must refuse copies")
bpy.ops.object.mode_set(mode='OBJECT')

# Two closed cubes have disjoint indices. Only the exact XYZ view joins a corner.
points = [tuple(v.co) for v in cube.data.vertices]
quads = [tuple(p.vertices) for p in cube.data.polygons]
quads[0] = tuple(reversed(quads[0]))  # Restore the outward face for the control.
for offset, expected in ((2.0, 1), (2.001, 0)):
    pair = fixture("Two cubes", quads + [tuple(i + 8 for i in q) for q in quads],
                   points + [tuple(x + offset for x in point) for point in points])
    state = snapshot(pair)
    counts = inspect(pair)
    for key in ("indexed", "positions"):
        check(counts[key]["boundary"] == 0 and counts[key]["nonmanifold"] == 0,
              "Unexpected bad edge")
    check(counts["indexed"]["nonmanifold_vertices"] == 0, "Indexed cubes incorrectly joined")
    check(counts["positions"]["nonmanifold_vertices"] == expected, "Wrong XYZ contact")
    check(counts["introduced_nonmanifold_vertices"] == expected, "Wrong new position count")
    check(snapshot(pair) == state, "Grouping changed input")
    blocked(pair)
bow = fixture("Pinch", [(0, 1, 2), (0, 3, 4)],
              [(0, 0, 0), (1, 0, 0), (0, 1, 0), (-1, 0, 0), (0, -1, 0)])
pinch = inspect(bow)
check(pinch["indexed"]["nonmanifold_vertices"] == 1 and
      pinch["positions"]["nonmanifold_vertices"] == 1 and
      pinch["introduced_nonmanifold_vertices"] == 0, "Existing defect marked as new")
blocked(bow)
branch = fixture("Branch", [(0, 1, 2), (1, 0, 3), (0, 1, 4)],
                 [(0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1), (0, -1, 0)])
check(inspect(branch)["positions"] == dict(boundary=6, nonmanifold=1,
                                          nonmanifold_vertices=2), "Missed branching links")
blocked(branch)
collapsed = fixture("Collapsed", [(0, 1, 2, 3)],
                    [(0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 0)])
check(inspect(collapsed)["positions"] is None, "A collapsed polygon must remain unknown")
blocked(collapsed)

# Rejections must be based on the current mesh, even after a successful check.
broken = fixture("Missing face", OUTWARD[:-1])
check(inspect(broken)["boundary"] == 3, "Missed opening")
check(inspect(broken)["positions"]["nonmanifold_vertices"] == 0,
      "An ordinary boundary is a valid link")
blocked(broken)
two = fixture("Two shells", OUTWARD + [tuple(i + 4 for i in f) for f in OUTWARD],
              [(offset + x, y, z) for offset in (0, 2)
               for x, y, z in [(0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1)]])
check(inspect(two)["shells"] == 2, "Missed the second shell")
blocked(two)
flat = fixture("Zero area", OUTWARD,
               [(0, 0, 0), (1, 0, 0), (2, 0, 0), (0, 0, 1)])
check(inspect(flat)["degenerate"] > 0, "Missed a zero-area face")
blocked(flat)
obj.modifiers.new(name="Unapplied", type='SUBSURF')
blocked(obj)
obj.modifiers.clear()
attrs = fixture("Corner data", DAMAGED)
attrs.data.color_attributes.new(name="Color", type='FLOAT_COLOR', domain='CORNER')
blocked(attrs)
keyed = fixture("Shape keys", DAMAGED)
keyed.shape_key_add(name="Basis")
blocked(keyed)

inside = fixture("Inside out", [tuple(reversed(f)) for f in OUTWARD])
check(inspect(inside)["flips"] == 4, "Missed inside-out shell")
repaired(inside)

# Force a late failure after allocation and assert that both new IDs are discarded.
verify = geometry._verify_copy
try:
    def reject(*args):
        raise ValueError("Injected verification failure")
    geometry._verify_copy = reject
    blocked(obj)
finally:
    geometry._verify_copy = verify

# Re-read from disk in the isolated test profile, never from a user's project.
source_name, copy_name, mirror_name = obj.name, copy.name, mirror.name
verified = snapshot(copy)
with tempfile.TemporaryDirectory() as path:
    target = str(Path(path) / "review.blend")
    bpy.ops.wm.save_as_mainfile(filepath=target, check_existing=False)
    bpy.ops.wm.open_mainfile(filepath=target, load_ui=False, use_scripts=False)
    original = bpy.data.objects[source_name]
    saved = bpy.data.objects[copy_name]
    check(snapshot(original) == before and snapshot(saved) == verified, "Round trip mismatch")
    check(bpy.data.objects[mirror_name].data == original.data != saved.data, "Lost data ownership")
    check(geometry.inspect_mesh(saved)[1] == [], "Saved copy no longer passes winding check")
print("Blender extension passed: install, inspection, copy, refusals, rollback and saved-file recheck")
