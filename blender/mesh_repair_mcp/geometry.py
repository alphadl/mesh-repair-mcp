# SPDX-FileCopyrightText: 2026 Agentic Mesh Repair contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Local-space topology checks. Only the temporary BMesh and a new mesh are edited."""

from math import isfinite

import bmesh
import bpy


def _face_links(rings, ids):
    """Each corner joins two neighbours in the central vertex's link.

    A regular link is one path or one cycle. Count incidences before testing
    connectivity so repeated arcs and edges with 3+ faces are not lost.
    """
    links = {}
    for ring in rings:
        loop = tuple(ids[i] for i in ring)
        if len(set(loop)) != len(loop):
            return None, None  # A polygon collapsed under the grouping.
        for i, center in enumerate(loop):
            links.setdefault(center, []).append((loop[i - 1], loop[(i + 1) % len(loop)]))
    bad = set()
    boundary = over = 0
    for center, arcs in links.items():
        neighbours = {}
        for a, b in arcs:
            neighbours.setdefault(a, []).append(b)
            neighbours.setdefault(b, []).append(a)
        boundary += sum(len(adj) == 1 for adj in neighbours.values())
        branches = sum(len(adj) > 2 for adj in neighbours.values())
        over += branches
        stack = [next(iter(neighbours))]
        while stack:
            stack.extend(neighbours.pop(stack.pop(), ()))
        if branches or neighbours:
            bad.add(center)
    # Every incident edge contributes once at each end.
    return dict(boundary=boundary // 2, nonmanifold=over // 2,
                nonmanifold_vertices=len(bad)), bad


def _vertex_views(mesh, rings):
    """Use local coordinates as exact keys without changing any mesh data."""
    groups = {}
    ids = [groups.setdefault(tuple(v.co), v.index) for v in mesh.vertices]
    indexed, raw = _face_links(rings, range(len(ids)))
    if len(groups) == len(ids):
        positions, grouped = indexed, raw
    else:
        positions, grouped = _face_links(rings, ids)
    introduced = None
    if grouped is not None and raw is not None:
        introduced = len(grouped.difference(ids[i] for i in raw))
    return dict(indexed=indexed, positions=positions,
                introduced_nonmanifold_vertices=introduced)


def inspect_mesh(obj):
    """Return plain counts and a face-index plan for one closed base mesh."""
    if not obj or obj.type != 'MESH' or obj.mode != 'OBJECT' or obj.data.is_editmode:
        raise ValueError("Select a mesh in Object Mode")
    mesh = obj.data
    if not mesh.polygons:
        raise ValueError("The mesh has no faces")
    if max(len(mesh.vertices), len(mesh.edges), len(mesh.loops)) > 600_000:
        raise ValueError("Inspect a smaller part (600,000 vertices, edges or corners max)")
    if any(not isfinite(c) for v in mesh.vertices for c in v.co):
        raise ValueError("Non-finite coordinates")
    # BMesh can skip malformed faces during import. Count repeats beforehand.
    seen = set()
    duplicates = 0
    for poly in mesh.polygons:
        key = tuple(sorted(poly.vertices))
        duplicates += int(key in seen)
        seen.add(key)
    del seen
    bm = bmesh.new()
    try:
        bm.from_mesh(mesh)
        bm.verts.index_update()
        faces = list(bm.faces)
        if len(faces) != len(mesh.polygons):
            raise ValueError("Blender could not preserve all source faces")
        # Source index correspondence is checked again before copying.
        original = [tuple(v.index for v in face.verts) for face in faces]
        if any(a != tuple(b.vertices) for a, b in zip(original, mesh.polygons)):
            raise ValueError("Face ordering changed during inspection")
        boundary = sum(e.is_boundary for e in bm.edges)
        wire = sum(e.is_wire for e in bm.edges)
        over = sum(len(e.link_faces) > 2 for e in bm.edges)
        conflicts = sum(e.is_manifold and not e.is_contiguous for e in bm.edges)
        bad_vertices = sum(not v.is_manifold for v in bm.verts)
        degenerate = sum(not (f.calc_area() > 0) for f in faces)
        pending = set(faces)
        visited = set()
        shells = 0
        while pending:
            shells += 1
            stack = [pending.pop()]
            while stack:
                for edge in stack.pop().edges:
                    if edge in visited:
                        continue
                    visited.add(edge)
                    for other in edge.link_faces:
                        if other in pending:
                            pending.remove(other)
                            stack.append(other)
        stats = dict(vertices=len(bm.verts), faces=len(faces), shells=shells,
                     boundary=boundary, wire=wire, overused=over, duplicates=duplicates,
                     degenerate=degenerate, nonmanifold_vertices=bad_vertices,
                     winding_conflicts=conflicts,
                     mirrored=obj.matrix_world.to_3x3().determinant() < 0,
                     self_intersections="unchecked")
        # Keep Blender's original checks for wire/loose geometry. The two
        # additional views count polygon links only, ignoring zero-area faces.
        rings = original if not degenerate else [
            ring for ring, f in zip(original, faces) if f.calc_area() > 0]
        stats.update(_vertex_views(mesh, rings))
        if (not stats["positions"] or not stats["indexed"]
                or stats["positions"]["nonmanifold_vertices"]
                or stats["indexed"]["nonmanifold_vertices"]):
            return stats, None
        if (shells != 1 or duplicates or boundary or wire or over or degenerate
                or bad_vertices or any(len(f.verts) > 4 for f in faces)):
            return stats, None
        # A single connected, closed shell has two possible orientations.
        # Use positive signed volume in object space, never the instance transform.
        bmesh.ops.recalc_face_normals(bm, faces=faces)
        if any(not e.is_contiguous for e in bm.edges):
            return stats, None
        extent = max(max(v.co[i] for v in bm.verts) - min(v.co[i] for v in bm.verts)
                     for i in range(3))
        bm.verts.ensure_lookup_table()
        bmesh.ops.translate(bm, verts=list(bm.verts), vec=-bm.verts[0].co)
        volume = bm.calc_volume(signed=True)
        if not isfinite(volume) or abs(volume) <= 1e-10 * extent ** 3:
            return stats, None
        flips = []
        for i, face in enumerate(faces):
            ring = tuple(v.index for v in face.verts)
            idx = ring.index(original[i][0])
            backwards = ring[(idx + 1) % len(ring)] == original[i][-1]
            if backwards != (volume < 0):
                flips.append(i)
        stats["flips"] = len(flips)
        return stats, flips
    finally:
        bm.free()


def blocker(obj):
    mesh = obj.data
    if obj.library or mesh.library or obj.override_library or mesh.override_library:
        return "Linked or overridden data"
    if obj.modifiers or mesh.shape_keys or mesh.has_custom_normals:
        return "Modifiers, shape keys or custom normals"
    if obj.animation_data or mesh.animation_data or obj.constraints or obj.rigid_body:
        return "Animated, constrained or simulated object"
    if obj.matrix_world.to_3x3().determinant() <= 0:
        return "Mirrored or singular world transform"
    uvs = set(mesh.uv_layers.keys())
    if any(a.domain == 'CORNER' and not a.is_internal and a.name not in uvs
           for a in mesh.attributes):
        return "Unsupported corner attributes"
    return None


def _bindings(obj):
    return [(slot.link, slot.material) for slot in obj.material_slots]


def _verify_copy(source, copy, flips):
    old, new = source.data, copy.data
    if (old == new or len(old.vertices) != len(new.vertices)
            or len(old.polygons) != len(new.polygons) or len(old.edges) != len(new.edges)
            or any(tuple(a.co) != tuple(b.co) for a, b in zip(old.vertices, new.vertices))
            or _bindings(source) != _bindings(copy)
            or list(old.uv_layers.keys()) != list(new.uv_layers.keys())):
        raise ValueError("Mesh positions, counts or material/UV layers changed")
    for i, (a, b) in enumerate(zip(old.polygons, new.polygons)):
        expected = list(a.vertices)
        if i in flips:
            expected.reverse()
        actual = list(b.vertices)
        start = actual.index(expected[0])
        if (actual[start:] + actual[:start] != expected
                or a.material_index != b.material_index or a.use_smooth != b.use_smooth):
            raise ValueError("Face correspondence or surface properties changed")
        for src, dst in zip(old.uv_layers, new.uv_layers):
            source_uv = {old.loops[j].vertex_index: tuple(src.uv[j].vector)
                         for j in a.loop_indices}
            if any(source_uv[new.loops[j].vertex_index] != tuple(dst.uv[j].vector)
                   for j in b.loop_indices):
                raise ValueError("UV coordinates changed")


def repair_copy(context, obj):
    """Recompute at click time. Roll back the new data blocks on any failure."""
    before, flips = inspect_mesh(obj)
    reason = blocker(obj)
    if reason:
        raise ValueError(reason)
    if flips is None:
        raise ValueError("Needs one closed orientable shell of triangles or quads")
    if not flips:
        raise ValueError("No winding changes needed")
    copy = mesh = None
    try:
        copy = obj.copy()
        mesh = obj.data.copy()
        copy.data = mesh
        copy.name = obj.name[:40] + "_Winding"
        copy.hide_render = True
        for index in flips:
            mesh.polygons[index].flip()
        mesh.update()
        _verify_copy(obj, copy, set(flips))
        after, remaining = inspect_mesh(copy)
        if remaining != [] or after['winding_conflicts']:
            raise ValueError("Winding recheck failed")
        # Keep overlapping geometry out of renders and hidden in the current view.
        context.scene.collection.objects.link(copy)
        context.view_layer.update()
        copy.hide_set(True, view_layer=context.view_layer)
        if obj.matrix_world != copy.matrix_world:
            raise ValueError("World transform changed")
        return copy, before, after
    except Exception:
        if copy is not None:
            bpy.data.objects.remove(copy, do_unlink=True)
        if mesh is not None and mesh.users == 0:
            bpy.data.meshes.remove(mesh)
        raise
