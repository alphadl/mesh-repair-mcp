"""Eight mesh_apply examples, measured in one headless Blender process.

The synthetic input dimensions are in model units. Each example is an
independent edit, not an assertion that an arbitrary part is ready to ship.
"""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

import numpy as np

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from mesh_repair_advanced import MeshData, RepairPolicy, RepairSession
from mesh_repair_advanced.runtime.runner import resolve_blender_executable


def run_in_blender(blender, script):
    """Run one trusted gallery producer, with no dependency on the user's scene."""
    executable = resolve_blender_executable(blender)
    if not executable:
        raise RuntimeError("Supply the path to a Blender executable.")
    with TemporaryDirectory(prefix="mesh-gallery-") as directory:
        output = Path(directory) / "pairs.json"
        subprocess.run(
            [
                executable,
                "-b",
                "--factory-startup",
                "--disable-autoexec",
                "--python-exit-code",
                "1",
                "--python",
                str(Path(script).resolve()),
                "--",
                str(output),
            ],
            check=True,
            timeout=240,
        )
        return json.loads(output.read_text(encoding="utf-8"))


def cases(blender):
    return run_in_blender(blender, __file__)


def ring(radius, z, n=24):
    angle = np.arange(n) * (2 * np.pi / n)
    return np.column_stack(
        (radius * np.cos(angle), radius * np.sin(angle), np.broadcast_to(z, n))
    )


def strip(rows, *, skip=(), wrap=True, bottom=False, top=False):
    """Join successive rows of points, optionally closing the ends with fans."""
    n = len(rows[0])
    points = list(np.vstack(rows))
    faces = []
    for k in range(len(rows) - 1):
        if k in skip:
            continue
        for j in range(n if wrap else n - 1):
            a, b = k * n + j, k * n + (j + 1) % n
            faces.extend(((a, b, b + n), (a, b + n, a + n)))
    for end, enabled in ((0, bottom), (len(rows) - 1, top)):
        if enabled:
            center = len(points)
            points.append(np.mean(rows[end], axis=0))
            for i in range(n):
                a, b = end * n + i, end * n + (i + 1) % n
                faces.append((center, a, b) if end else (center, b, a))
    return MeshData(points, faces)


def cap():
    return strip(
        [
            ring(r, z)
            for r, z in (
                (1.20, 0),
                (1.20, 0.2),
                (1, 0.3),
                (1, 0.66),
                (0.89, 0.77),
                (0.59, 0.77),
                (0.51, 0.68),
            )
        ],
        bottom=True,
    )


def bell():
    z = np.linspace(-0.8, 0.8, 15)
    radii = (
        0.37
        + 0.90 * np.exp(-2 * (z + 0.8))
        + 0.12 * np.exp(-(((z - 0.48) / 0.23) ** 2))
    )
    return strip([ring(r, h, 48) for r, h in zip(radii, z)], top=True)


def joint():
    shaft = strip([ring(0.55, -1.55), ring(0.55, 1.55)], bottom=True, top=True)
    boss = strip([ring(0.66, -0.13), ring(0.66, 1.24)], bottom=True, top=True)
    return MeshData(
        np.vstack((shaft.vertices[:, [2, 0, 1]], boss.vertices)),
        np.vstack((shaft.faces, boss.faces + len(shaft.vertices))),
    )


def dome():
    # Alternating height noise on an otherwise rotationally symmetric canopy.
    rows = []
    for i, r in enumerate(np.linspace(1.5, 0.15, 10)):
        noise = 0.16 * (-1.0) ** (np.arange(24) + i) if 1 <= i <= 8 else 0
        rows.append(ring(r, 0.95 * (1 - (r / 1.5) ** 2) + noise))
    return strip(rows, top=True)


def arch():
    angle = np.linspace(-1.3, 1.3, 17)
    return strip(
        [
            np.column_stack((np.sin(angle), np.full(17, y), np.cos(angle)))
            for y in np.linspace(-0.8, 0.8, 6)
        ],
        wrap=False,
    )


def gear():
    radii = np.tile([1.18, 1.42, 1.42, 1.18], 12)
    return strip(
        [
            ring(r, z, len(radii))
            for r, z in (
                (radii, -0.2),
                (radii, 0.2),
                (0.64, 0.2),
                (0.64, 0.53),
                (0.36, 0.53),
                (0.36, -0.2),
            )
        ]
    )


def hose():
    return strip(
        [
            ring(r, z)
            for r, z in (
                (0.96, -1.15),
                (0.96, -0.96),
                (0.7, -0.78),
                (0.54, -0.37),
                (0.54, -0.12),
                (0.54, 0.12),
                (0.54, 0.37),
                (0.7, 0.78),
                (0.96, 0.96),
                (0.96, 1.15),
            )
        ],
        skip=(4,),
    )


def junction():
    # A single edge joins three fins. Splitting indices changes connectivity,
    # not vertex positions. Highlight only triangles incident to the bad edge.
    vertices = [[-1, 0, 0], [1, 0, 0]]
    faces = []
    for y, z in [(-1, 0), (1, 0), (0, 1)]:
        k = len(vertices)
        vertices.extend([[-1, y, z], [1, y, z]])
        faces.extend([[0, 1, k + 1], [0, k + 1, k]])
    return MeshData(vertices, faces)


def snapshot(mesh, highlight):
    return {
        "vertices": mesh.vertices.tolist(),
        "faces": mesh.faces.tolist(),
        "highlightFaces": np.flatnonzero(highlight).tolist()
        if highlight is not None
        else [],
    }


def measure(report):
    return {
        key: report[key]
        for key in (
            "num_vertices",
            "num_faces",
            "boundary_edges",
            "num_components",
            "non_manifold_edges",
            "self_intersection_candidates",
        )
    }


def pair(case_id, title, view, summary, mesh, operation, parameters, policy):
    import bpy

    session = RepairSession(mesh, backend="blender", policy=RepairPolicy(**policy))
    event = session.apply(operation, parameters)
    if not event.get("changed"):
        raise RuntimeError(
            f"{operation} failed: {event.get('reasons', event['status'])}"
        )
    candidate = session.mesh
    baseline = measure(event["before"])
    result = measure(event["after"])
    old_faces = new_faces = None
    key, unit = "boundary_edges", "open edges"

    if operation == "fill_holes":
        old_faces = (mesh.faces >= 144).sum(axis=1) == 2
        new_faces = ((candidate.faces >= 144) & (candidate.faces < 168)).all(axis=1)
        valid = baseline[key] == 24 and result[key] == 0 and new_faces.sum() == 22
    elif operation == "decimate":
        key, unit = "num_faces", "triangles"
        valid = 0 < result[key] < baseline[key] // 2
    elif operation == "voxel_remesh":
        key, unit = "num_components", "shells"
        old_faces = np.arange(len(mesh.faces)) >= len(mesh.faces) // 2
        valid = (
            baseline[key] == 2 and result[key] == 1 and result["boundary_edges"] == 0
        )
    elif operation == "smooth_region":
        key, unit = "ring_ripple", "ripple"
        ids = np.array(parameters["region"]["vertex_indices"])
        for metrics, surface in ((baseline, mesh), (result, candidate)):
            z = surface.vertices[ids, 2].reshape(-1, 24)
            metrics[key] = float(np.ptp(z, axis=1).max())
        fixed = np.setdiff1d(np.arange(len(mesh.vertices)), ids)
        valid = result[key] < baseline[key] / 2 and np.array_equal(
            mesh.vertices[fixed], candidate.vertices[fixed]
        )
    elif operation == "solidify":
        new_faces = (candidate.faces < len(mesh.vertices)).any(axis=1) & (
            candidate.faces >= len(mesh.vertices)
        ).any(axis=1)
        valid = baseline[key] > 0 and result[key] == 0
    elif operation == "bisect_plane":
        key, unit = "num_faces", "triangles"
        threshold = parameters["plane_co"][1]
        old_faces = np.mean(mesh.vertices[mesh.faces, 1], axis=1) < threshold
        new_faces = np.isclose(candidate.vertices[candidate.faces, 1], threshold).any(
            axis=1
        )
        valid = (
            result[key] < baseline[key]
            and candidate.vertices[:, 1].min() >= threshold - 1e-5
        )
    elif operation == "stitch_boundaries":
        key, unit = "num_components", "parts"
        old_faces = (np.abs(mesh.vertices[mesh.faces, 2]) < 0.13).any(axis=1)
        new_faces = (np.abs(candidate.vertices[candidate.faces, 2]) < 0.01).any(axis=1)
        valid = (
            baseline[key] == 2 and result[key] == 1 and result["boundary_edges"] == 48
        )
    elif operation == "repair_non_manifold":
        key, unit = "non_manifold_edges", "non-manifold edges"
        old_faces = (mesh.faces < 2).sum(axis=1) == 2
        valid = (
            baseline[key] == 1
            and result[key] == 0
            and len(candidate.faces) == len(mesh.faces)
        )
    else:
        raise ValueError(operation)
    if not valid:
        raise RuntimeError(f"Unexpected edit in {case_id}: {baseline} -> {result}")

    def label(value):
        if key == "ring_ripple":
            return f"{value:.3g} peak to peak"
        return f"{value:,} {unit if value != 1 else unit[:-1]}"

    return {
        "id": case_id,
        "title": title,
        "tool": "mesh_apply",
        "operation": operation,
        "summary": summary,
        "beforeLabel": label(baseline[key]),
        "afterLabel": label(result[key]),
        "view": view,
        "before": snapshot(mesh, old_faces),
        "after": snapshot(candidate, new_faces),
        "recipe": {
            "operation": operation,
            "parameters": parameters,
            "policy": policy,
            "blender": bpy.app.version_string,
            "measurements": {"before": baseline, "after": result},
        },
    }


def generate():
    yield pair(
        "cap-opening",
        "Seal a missing cap",
        [2, -4, 4.5],
        "Only the recessed top is missing. Fill its circular rim and keep the stepped flange.",
        cap(),
        "fill_holes",
        {"max_edges": 24},
        {"allow_fill_holes": True, "require_closed": True},
    )
    yield pair(
        "bell-reduction",
        "Simplify a turned bell",
        [2, -4, 2],
        "Reduce the triangle budget on a curved surface. Inspect the lip in wireframe for lost detail.",
        bell(),
        "decimate",
        {"target_faces": 200},
        {"allow_decimation": True},
    )
    yield pair(
        "voxel-joint",
        "Rebuild a shaft joint",
        [2, -4, 2.4],
        "Fuse two overlapping solids on a voxel grid. Inspect the rounded edges before using this approximation.",
        joint(),
        "voxel_remesh",
        {"voxel_size": 0.16},
        {
            "allow_voxel_remesh": True,
            "allow_component_removal": True,
            "max_faces_ratio": 18,
            "max_displacement_ratio": 0.2,
        },
    )
    yield pair(
        "rippled-dome",
        "Smooth a rippled canopy",
        [1, -3, 1.25],
        "Smooth eight interior rings and preserve the rim. Compare the largest height range within a ring, in model units.",
        dome(),
        "smooth_region",
        {
            "region": {"vertex_indices": list(range(24, 216))},
            "strength": 0.65,
            "iterations": 5,
        },
        {"allow_shape_edit": True, "max_displacement_ratio": 0.1},
    )
    yield pair(
        "arch-thickness",
        "Give an arch thickness",
        [2, -4, 2],
        "Offset the curved skin on both sides and connect the perimeter to form walls.",
        arch(),
        "solidify",
        {"thickness": 0.25, "offset": 0},
        {"allow_solidify": True, "max_displacement_ratio": 0.15},
    )
    yield pair(
        "gear-section",
        "Section a gear shell",
        [1.5, -4, 3],
        "Cut the open gear housing to reveal the stepped hub. The cut remains uncapped for inspection.",
        gear(),
        "bisect_plane",
        {"plane_co": [0, -0.11, 0], "plane_no": [0, -1, 0], "clear_outer": True},
        {"allow_topology_change": True, "max_displacement_ratio": 0.5},
    )
    yield pair(
        "hose-seam",
        "Stitch a hose seam",
        [2, -4, 1.25],
        "Join matching rings at their midpoints. Both flared ends stay open.",
        hose(),
        "stitch_boundaries",
        {
            "loop_a": list(range(96, 120)),
            "loop_b": list(range(120, 144)),
            "max_distance": 0.25,
        },
        {
            "allow_topology_change": True,
            "allow_union": True,
            "max_displacement_ratio": 0.1,
        },
    )
    yield pair(
        "shared-edge",
        "Split a three-way seam",
        [3, -4, 2.6],
        "Three fins share one edge. Split the indices into separate patches at the same positions and inspect the exposed boundaries.",
        junction(),
        "repair_non_manifold",
        {"strategy": "split"},
        {"allow_topology_change": True},
    )


if __name__ == "__main__":
    if sys.argv[-2:-1] != ["--"]:
        raise SystemExit("Run via the gallery builder with Blender.")
    with Path(sys.argv[-1]).open("x", encoding="utf-8") as output_file:
        json.dump(list(generate()), output_file, allow_nan=False)
