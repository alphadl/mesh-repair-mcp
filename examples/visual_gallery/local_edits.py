"""Local geometry studies for the gallery. All lengths use model coordinates."""

from __future__ import annotations

from functools import partial
import json
from pathlib import Path
import sys

import numpy as np

if __name__ == "__main__":
    sys.path[:0] = [
        str(Path(__file__).resolve().parent),
        str(Path(__file__).resolve().parents[2] / "src"),
    ]

if __package__:
    from .blender_cases import measure, ring, run_in_blender, strip
else:
    from blender_cases import measure, ring, run_in_blender, strip

from mesh_repair_advanced import MeshData, RepairPolicy, RepairSession
from mesh_repair_advanced.operations import OPERATIONS


def cases(blender):
    return run_in_blender(blender, __file__)


def join(a, b):
    return MeshData(
        np.vstack((a.vertices, b.vertices)),
        np.vstack((a.faces, b.faces + len(a.vertices))),
    )


def box(x, y, height):
    bottom = np.array([[-x, -y, 0], [x, -y, 0], [x, y, 0], [-x, y, 0]])
    return strip([bottom, bottom + (0, 0, height)], bottom=True, top=True)


def seamed_panel():
    # Five pairs lie within the weld radius. All other spacings exceed it.
    def wing(start, stop):
        x = np.linspace(start, stop, 4)
        return strip(
            [
                np.column_stack((x, np.full(4, y), 0.32 * (1 - x**2) + 0.2 * y**2))
                for y in np.linspace(-1, 1, 5)
            ],
            wrap=False,
        )

    return join(wing(-1.4, -0.1), wing(0.1, 1.4))


def sliver():
    # A single short perimeter edge creates a narrow sector at the front.
    angles = np.linspace(-np.pi / 2, 1.5 * np.pi, 12, endpoint=False)
    angles = np.insert(angles, 1, angles[0] + 0.095)
    points = np.column_stack([np.cos(angles), np.sin(angles), np.zeros(len(angles))])
    n = len(points)
    return MeshData(
        np.vstack((points, [0, 0, 0.4])),
        [[n, i, (i + 1) % n] for i in range(n)],
    )


def obstructed_bore():
    n = 16
    rows = [ring(r, z, n) for r, z in [(1, 0), (1, 0.5), (0.55, 0.5), (0.55, 0)]]
    # Join the final row to the initial one by sharing vertex indices.
    tube = strip(rows + [rows[0]])
    cap = [[4 * n, 2 * n + i, 2 * n + (i + 1) % n] for i in range(n)]
    return MeshData(
        np.vstack((tube.vertices[: 4 * n], [0, 0, 0.5])),
        np.vstack((tube.faces % (4 * n), cap)),
    )


def crystal():
    points = np.vstack((ring(1, 0, 8), [0, 0, 1.1], [0, 0, -0.7]))
    faces = []
    for i in range(8):
        j = (i + 1) % 8
        faces.extend([(8, i, j), (9, j, i)])
    return MeshData(points, faces)


def edge_id(mesh, a, b):
    # mesh_elements uses this same ordering for undirected edge indices.
    edges = {tuple(sorted(edge)) for f in mesh.faces for edge in zip(f, np.roll(f, -1))}
    return sorted(edges).index(tuple(sorted((a, b))))


def open_plug():
    rim = np.array(
        [
            [-1, -0.5, 0],
            [-0.7, -0.8, 0],
            [0.7, -0.8, 0],
            [1, -0.5, 0],
            [1, 0.5, 0],
            [0.7, 0.8, 0],
            [-0.7, 0.8, 0],
            [-1, 0.5, 0],
        ]
    )
    return strip([rim, rim + [0, 0, 0.65], rim * 0.88 + [0, 0, 0.78]], bottom=True)


def corrugated_sheet():
    x = np.linspace(-2, 2, 9)
    return strip(
        [
            np.column_stack((x, np.full(9, y), 0.26 * np.cos(2 * x) + 0.08 * y * y))
            for y in np.linspace(-1.5, 1.5, 7)
        ],
        wrap=False,
    )


def crossing():
    return MeshData(
        [[-2, -2, 0], [2, -2, 0], [0, 2, 0], [-1, 0, -1], [1, 0, -1], [0, 0, 1]],
        [[0, 1, 2], [3, 4, 5]],
    )


def spike():
    # A misplaced point pierces a second sheet. Smoothing draws it back.
    def sheet(size, z):
        x = np.linspace(-size, size, 7)
        return strip(
            [np.column_stack((x, np.full(7, y), np.full(7, z))) for y in x], wrap=False
        )

    lower = sheet(1.5, 0)
    lower.vertices[24, 2] = 1.3
    return join(lower, sheet(0.85, 0.68))


def bracket():
    post = strip([ring(0.5, 0.13, 10), ring(0.5, 1.55, 10)], bottom=True, top=True)
    post.vertices[:, 0] += 0.52
    return join(box(1.45, 0.85, 0.42), post)


def pair(source, operation, parameters, title, summary, view, metric, unit, **limits):
    """Apply with the permissions required by this edit; record its actual output."""
    import bpy

    spec = OPERATIONS[operation]
    policy = {
        key: True
        for key in [spec["permission"], *spec.get("additional_permissions", [])]
        if key
    }
    policy.update(limits)
    session = RepairSession(source, backend="blender", policy=RepairPolicy(**policy))
    event = session.apply(operation, parameters)
    if event["status"] != "accepted" or not event["changed"]:
        raise RuntimeError(f"{operation} failed: {event.get('reasons')}")
    result = session.mesh

    def payload(mesh):
        data = {"vertices": mesh.vertices.tolist(), "faces": mesh.faces.tolist()}
        if operation == "delete_faces" and mesh is source:
            data["highlightFaces"] = parameters["region"]["face_indices"]
        return data

    def label(value):
        word = unit[:-1] if value == 1 and unit.endswith("s") else unit
        return f"{value:.2f} {word}" if isinstance(value, float) else f"{value} {word}"

    before, after = measure(event["before"]), measure(event["after"])
    key = metric
    for mesh, report in ((source, before), (result, after)):
        if operation == "flip_edges":
            a, b = sorted(set(mesh.faces[0]) & set(mesh.faces[1]))
            report["diagonal_vertices"] = [int(a), int(b)]
            report[key] = float(np.linalg.norm(mesh.vertices[a] - mesh.vertices[b]))
        elif operation == "repair_thin_walls":
            report[key] = float(np.ptp(mesh.vertices[:, 2]))

    # A changed fingerprint alone does not prove that the target defect improved.
    if operation in (
        "split_edges",
        "remesh_region",
        "cut_intersections",
        "repair_thin_walls",
    ):
        valid = after[key] > before[key]
    else:
        valid = after[key] < before[key]
    if operation in (
        "fill_patch",
        "delete_faces",
        "collapse_edges",
        "union_components",
    ):
        valid = valid and event["after"]["is_closed"] and event["after"]["is_manifold"]
    if operation == "weld_vertices":
        valid = valid and after["num_components"] == 1
    if operation == "cut_intersections":
        valid = valid and after["num_components"] == 2
    if not valid:
        raise RuntimeError(f"Unexpected {operation} result: {before} -> {after}")
    return {
        "id": operation.replace("_", "-"),
        "tool": "mesh_apply",
        "operation": operation,
        "title": title,
        "summary": summary,
        "view": view,
        "before": payload(source),
        "after": payload(result),
        "beforeLabel": label(before[key]),
        "afterLabel": label(after[key]),
        "recipe": {
            "blender": bpy.app.version_string,
            "backend": "blender",
            "operation": operation,
            "parameters": parameters,
            "policy": policy,
            "measurements": {"before": before, "after": after},
        },
    }


def studies():
    yield partial(
        pair,
        seamed_panel(),
        "weld_vertices",
        {"distance": 0.21},
        "Weld a panel seam",
        "Weld five nearby vertex pairs. The gap closes while the outside perimeter stays open.",
        [0.65, -2, 2.4],
        "num_vertices",
        "vertices",
        allow_component_removal=True,
        max_displacement_ratio=0.08,
    )

    yield partial(
        pair,
        sliver(),
        "dissolve_degenerate",
        {"distance": 0.1},
        "Dissolve a narrow sector",
        "A perimeter edge shorter than 0.10 creates a sliver. Dissolve it without rebuilding the fan.",
        [0.1, -2, 2.9],
        "num_faces",
        "triangles",
    )

    tube = obstructed_bore()
    cap = list(range(len(tube.faces) - 16, len(tube.faces)))
    yield partial(
        pair,
        tube,
        "delete_faces",
        {"region": {"face_indices": cap}, "remove_unused_vertices": True},
        "Remove a bore cover",
        "An extra disk seals the bore and shares its rim with both walls. Delete just the disk.",
        [1, -2, 2.7],
        "non_manifold_edges",
        "non-manifold edges",
        max_displacement_ratio=0.25,
    )

    triangle = MeshData([[-1.5, -1, 0], [1.5, -1, 0], [0.1, 1.35, 0]], [[0, 1, 2]])
    yield partial(
        pair,
        triangle,
        "split_edges",
        {"edge_indices": [0, 1, 2]},
        "Subdivide a triangle",
        "Insert a midpoint on each edge. The four smaller triangles cover the original surface.",
        [0.05, -0.8, 4],
        "num_faces",
        "triangles",
    )

    gem = crystal()
    yield partial(
        pair,
        gem,
        "collapse_edges",
        {"edge_indices": [edge_id(gem, 6, 7)], "max_length": 0.8},
        "Collapse a facet edge",
        "Merge two neighboring equator vertices at their midpoint. The crystal remains closed.",
        [1, -3, 1.4],
        "num_faces",
        "triangles",
        max_displacement_ratio=0.18,
    )

    quad = MeshData(
        [[0, 0, 0], [2, 0, 0], [2.6, 1.5, 0], [0, 1, 0]], [[0, 1, 2], [0, 2, 3]]
    )

    yield partial(
        pair,
        quad,
        "flip_edges",
        {"edge_indices": [edge_id(quad, 0, 2)]},
        "Flip the diagonal",
        "Replace the long diagonal with a shorter one. The four corners stay fixed.",
        [0.05, -0.65, 3],
        "diagonal_length",
        "diagonal",
    )

    yield partial(
        pair,
        open_plug(),
        "fill_patch",
        {"loop": list(range(16, 24)), "fair_iterations": 2},
        "Patch an octagonal rim",
        "Cap the selected rim and smooth only the new interior vertices. The bevel stays in place.",
        [1.3, -2.2, 2.5],
        "boundary_edges",
        "boundary edges",
        max_displacement_ratio=0.3,
    )

    yield partial(
        pair,
        corrugated_sheet(),
        "remesh_region",
        {
            "region": {
                "vertex_indices": [9 * y + x for y in range(1, 6) for x in range(2, 7)]
            },
            "target_edge_length": 0.26,
            "iterations": 2,
        },
        "Refine a curved panel",
        "Increase triangle density inside a selected region while preserving the outer boundary.",
        [1, -3, 2.9],
        "num_faces",
        "triangles",
        max_faces_ratio=8,
    )

    yield partial(
        pair,
        box(1.4, 0.78, 0.10),
        "repair_thin_walls",
        {"region": {"component": 0}, "min_thickness": 0.42, "max_displacement": 0.17},
        "Thicken a thin wall",
        "Separate the slab faces with a bounded offset. This measures the slab along Z only.",
        [1.1, -3.6, 1.2],
        "z_thickness",
        "Z thickness",
        max_displacement_ratio=0.06,
    )

    yield partial(
        pair,
        crossing(),
        "cut_intersections",
        {},
        "Trace a crossing",
        "Split each sheet along the intersection curve. The two sheets remain separate.",
        [1, -3, 1.6],
        "num_faces",
        "triangles",
        max_faces_ratio=8,
    )

    yield partial(
        pair,
        spike(),
        "fix_self_intersections",
        {"max_rounds": 2, "iterations": 2, "strength": 0.45},
        "Relax a piercing spike",
        "Local smoothing retracts the spike. The candidate count comes from a floating-point BVH check.",
        [1.2, -3, 1.45],
        "self_intersection_candidates",
        "BVH pairs",
        max_displacement_ratio=0.32,
    )

    yield partial(
        pair,
        bracket(),
        "union_components",
        {},
        "Fuse a mounting post",
        "Union the overlapping post and base. The joint becomes one connected solid.",
        [1.65, -3, 2.05],
        "num_components",
        "components",
        max_displacement_ratio=0.2,
    )


def generate():
    """Report every failing study in the same run, never publish a partial set."""
    errors = []
    for study in studies():
        try:
            case = study()
        except Exception as exc:
            errors.append(f"{study.args[1]}: {exc}")
        else:
            print(
                f"{case['id']}: {case['beforeLabel']} -> {case['afterLabel']}",
                flush=True,
            )
            yield case
    if errors:
        raise RuntimeError("\n".join(errors))


if __name__ == "__main__":
    if sys.argv[-2:-1] != ["--"]:
        raise SystemExit("Run via the gallery builder with Blender.")
    data = list(generate())
    with Path(sys.argv[-1]).open("x", encoding="utf-8") as output_file:
        json.dump(data, output_file, allow_nan=False)
