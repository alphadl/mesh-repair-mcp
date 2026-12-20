"""Generate the gallery's CAD exports and NumPy repairs without Blender.

Display colors mark affected faces or isolated vertices, never a displacement.
All coordinates and indices in the output come from the actual mesh snapshots.
"""

from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from agentic_mesh.plate_demo import CONTRACT, plate, write_stl
from mesh_repair_advanced.cad import mesh_check, mesh_deliver, mesh_fix
from mesh_repair_advanced.core import RepairSession
from mesh_repair_advanced.io import load_mesh, save_mesh
from mesh_repair_advanced.models import MeshData, RepairPolicy
from mesh_repair_advanced.workspace import WorkspaceManager


def _snapshot(mesh, faces=(), vertices=()):
    return {
        "vertices": mesh.vertices.tolist(),
        "faces": mesh.faces.tolist(),
        "highlightFaces": [int(i) for i in faces],
        "highlightVertices": [int(i) for i in vertices],
    }


def _plates(folder):
    """A checker does not edit the drawing. Rebuild each plate from source."""
    samples = {}
    for key, args in (
        ("nominal", {}),
        ("offset", {"dx": 0.5}),
        ("missing", {"missing": True}),
    ):
        path = folder / f"{key}.stl"
        write_stl(path, plate(**args))
        report = mesh_check(str(path), acceptance=CONTRACT)
        expected = "ready" if key == "nominal" else "failed"
        if report["status"] != expected:
            raise ValueError(f"Unexpected {key} verdict: {report['status']}")
        mesh = load_mesh(path)
        # All three corners lie on the right bore wall, not the broad top face.
        radial = np.linalg.norm(
            mesh.vertices[:, :2] - [20 + args.get("dx", 0), 0], axis=1
        )
        wall = np.flatnonzero(np.all(np.isclose(radial[mesh.faces], 2.5), axis=1))
        holes = report["checks"]["holes"]
        samples[key] = (
            _snapshot(mesh, wall),
            {
                "parameters": args,
                "status": report["status"],
                "holeCount": holes["actual_count"],
                "spacing": holes.get("measured_spacing"),
            },
        )

    for key in ("offset", "missing"):
        before, old = samples[key]
        after, new = samples["nominal"]
        spacing = key == "offset"

        def label(reading):
            if spacing:
                return f"{reading['spacing']:.2f} mm"
            return (
                "1 bore"
                if reading["holeCount"] == 1
                else f"{reading['holeCount']} bores"
            )

        yield {
            "id": "plate-spacing" if spacing else "plate-hole",
            "title": "Correct the hole spacing"
            if spacing
            else "Restore the missing bore",
            "tool": "mesh_check",
            "operation": "mesh_check",
            "summary": (
                "Move the right bore back 0.50 mm in the CAD source and re-export."
                if spacing
                else "Add the missing right bore in the CAD source and re-export."
            )
            + " The checker reads each STL without modifying it.",
            "view": [0.4, -1, 1.95],
            "before": before,
            "after": after,
            "beforeLabel": label(old),
            "afterLabel": label(new),
            "recipe": {
                "generator": "agentic_mesh.plate_demo.plate",
                "acceptance": CONTRACT,
                "before": old,
                "after": new,
            },
        }


def _sweep(rings, *, loop=True):
    """Join matching contour samples. Cap open sweeps at both ends."""
    rings = np.array(rings)
    count, width, _ = rings.shape
    vertices = rings.reshape(-1, 3).tolist()
    faces = []
    for i in range(count if loop else count - 1):
        for j in range(width):
            lower, upper = i * width, (i + 1) % count * width
            k = (j + 1) % width
            faces.extend(
                [[lower + j, lower + k, upper + k], [lower + j, upper + k, upper + j]]
            )
    if not loop:
        for index in (0, count - 1):
            center = len(vertices)
            vertices.append(rings[index].mean(axis=0).tolist())
            for j in range(width):
                a, b = index * width + j, index * width + (j + 1) % width
                faces.append([center, a, b] if index else [center, b, a])
    return MeshData(vertices, faces)


def _lathe(profile, segments):
    angles = np.arange(segments) * (2 * np.pi / segments)
    return _sweep(
        [
            np.column_stack(
                (r * np.cos(angles), r * np.sin(angles), np.full(segments, z))
            )
            for r, z in profile
        ]
    )


def _rotor(folder):
    """A seven-blade rotor with a locally reversed section on the top."""
    n = 84
    t = np.arange(n) * (2 * np.pi / n)
    radius = 1.1 + 1.8 * (0.5 + 0.5 * np.cos(7 * t)) ** 1.8
    good = _lathe(
        [
            (radius, 0),
            (radius, 0.32),
            (0.97, 0.32),
            (0.97, 0.58),
            (0.86, 0.69),
            (0.44, 0.69),
            (0.44, 0),
        ],
        n,
    )
    before = good.copy()
    center = before.vertices[before.faces].mean(axis=1)
    patch = np.flatnonzero((center[:, 0] > 0.45) & np.isclose(center[:, 2], 0.32))
    before.faces[patch] = before.faces[patch][:, [0, 2, 1]]
    source, output = folder / "rotor.npz", folder / "corrected.npz"
    save_mesh(before, source)
    workspace = WorkspaceManager(folder / "workspace")
    contract = {"expected_genus": 1, "expected_components": 1}
    baseline = mesh_check(str(source), acceptance=contract)
    fixed = mesh_fix(workspace, str(source), acceptance=contract)
    if baseline["status"] != "failed" or fixed["status"] != "ready":
        raise ValueError(
            f"Unexpected rotor verdict: {fixed['failed_checks']} {fixed['review_reasons']}"
        )
    mesh_deliver(
        workspace, fixed["session_id"], str(output), expected_version=fixed["version"]
    )
    after = load_mesh(output)
    np.testing.assert_array_equal(after.vertices, good.vertices)
    np.testing.assert_array_equal(after.faces, good.faces)
    return {
        "id": "propeller-winding",
        "title": "Reorient the rotor blades",
        "summary": "The highlighted triangles face inward on the original. Reorient a copy and verify the saved NPZ against the intended rotor geometry.",
        "tool": "mesh_fix",
        "operation": "orient",
        "view": [1, -1.3, 2.5],
        "before": _snapshot(before, patch),
        "after": _snapshot(after, patch),
        "beforeLabel": f"{len(patch)} flipped faces",
        "afterLabel": "0 flipped faces",
        "recipe": {
            "acceptance": contract,
            "beforeStatus": baseline["status"],
            "afterStatus": fixed["status"],
            "workflow": ["mesh_check", "mesh_fix", "mesh_deliver"],
            "flippedFaceCount": len(patch),
        },
    }


def _repair(mesh, action, metric, unit, *, policy=None):
    """Use the same guarded session edit as mesh_apply on the NumPy backend."""
    session = RepairSession(
        mesh, backend="numpy", policy=RepairPolicy(**(policy or {}))
    )
    event = session.apply(action)
    if event["status"] != "accepted":
        raise ValueError(event["reasons"])
    before, after = (event[key][metric] for key in ("before", "after"))
    if before <= 0 or after != 0:
        raise ValueError(f"Unexpected {metric}: {before} -> {after}")
    return session.mesh, {
        "tool": "mesh_apply",
        "operation": action,
        "beforeLabel": f"{before} {unit.removesuffix('s') if before == 1 else unit}",
        "afterLabel": f"{after} {unit}",
        "recipe": {
            "backend": "numpy",
            "operation": action,
            "parameters": {},
            "policy": policy or {},
            "metric": metric,
            "before": before,
            "after": after,
        },
    }


def _fins():
    # Steep but sloped fin walls keep each cross-section well-defined.
    stations = [(0, 0.35)]
    for i in range(6):
        stations.extend(
            [(i + 0.25, 0.35), (i + 0.33, 1.9), (i + 0.67, 1.9), (i + 0.75, 0.35)]
        )
    stations.append((6, 0.35))
    good = _sweep(
        [[(x, -2, 0), (x, 2, 0), (x, 2, z), (x, -2, z)] for x, z in stations],
        loop=False,
    )
    center = good.vertices[good.faces].mean(axis=1)
    patch = np.flatnonzero(
        (center[:, 0] > 2.2) & (center[:, 0] < 3.8) & (center[:, 2] > 0.35)
    )
    before = MeshData(good.vertices, np.vstack((good.faces, good.faces[patch])))
    after, info = _repair(before, "clean", "duplicate_faces", "duplicate faces")
    np.testing.assert_array_equal(
        after.vertices[after.faces], good.vertices[good.faces]
    )
    return {
        **info,
        "id": "duplicated-fins",
        "title": "Deduplicate heat sink fins",
        "summary": "Repeated faces lie directly on two fins. Keep one copy of each triangle without changing the profile.",
        "view": [1, -1.7, 1.25],
        "before": _snapshot(
            before, [*patch, *range(len(good.faces), len(before.faces))]
        ),
        "after": _snapshot(after, patch),
    }


def _duct():
    # Split the two sides of a transverse section into separate index rings.
    n = 32
    profile = [
        (1, 0),
        (1, 0.5),
        (1.3, 1.1),
        (1.4, 1.3),
        (1.5, 1.5),
        (2, 2.5),
        (2.2, 2.5),
        (2.2, 2.7),
        (1.92, 2.7),
        (1.3, 1.3),
        (0.88, 0.5),
        (0.88, 0),
    ]
    body = _lathe(profile, n)
    z = body.vertices[:, 2]
    seam = np.flatnonzero(z == 1.3)
    face_z = z[body.faces]
    upper = face_z.mean(axis=1) > 1.3
    duplicate = np.arange(len(z))
    duplicate[seam] = np.arange(len(seam)) + len(z)
    faces = body.faces.copy()
    faces[upper] = duplicate[faces[upper]]
    before = MeshData(np.vstack((body.vertices, body.vertices[seam])), faces)
    after, info = _repair(
        before,
        "clean",
        "boundary_edges",
        "open edges",
        policy={"allow_component_removal": True},
    )
    # Joining the two components needs permission, but no triangle may be lost.
    np.testing.assert_array_equal(
        before.vertices[before.faces], after.vertices[after.faces]
    )
    patch = np.flatnonzero(np.any(face_z == 1.3, axis=1))
    return {
        **info,
        "id": "split-seam",
        "title": "Weld a flared duct",
        "summary": "The wall sections meet at coincident rings but use separate indices. Merge exact matches without moving any face corners.",
        "view": [1, -1.7, 1.05],
        "before": _snapshot(before, patch),
        "after": _snapshot(after, patch),
    }


def _spring():
    phi = np.arange(10) * (2 * np.pi / 10)
    radius = 1.25 + 0.22 * np.cos(phi)
    coil = _sweep(
        [
            np.column_stack(
                (radius * np.cos(t), radius * np.sin(t), 0.13 * t - 0.22 * np.sin(phi))
            )
            for t in np.linspace(0, 8 * np.pi, 97)
        ],
        loop=False,
    )
    before = MeshData(coil.vertices, coil.faces[:, ::-1])
    after, info = _repair(before, "orient", "inward_components", "inward shells")
    np.testing.assert_array_equal(after.vertices, before.vertices)
    np.testing.assert_array_equal(
        np.sort(after.faces, axis=1), np.sort(before.faces, axis=1)
    )
    faces = range(len(before.faces))
    return {
        **info,
        "id": "inward-spring",
        "title": "Turn spring normals outward",
        "summary": "All normals on this closed spring point inward. Reversing the shell changes its winding while preserving its shape.",
        "view": [0.8, -1.7, 0.85],
        "before": _snapshot(before, faces),
        "after": _snapshot(after, faces),
    }


def _nut():
    n = 36
    t = np.arange(n) * (2 * np.pi / n)
    side = 1.4 / np.cos((t % (np.pi / 3)) - np.pi / 6)
    nut = _lathe(
        [
            (side * 0.9, 0),
            (side, 0.12),
            (side, 0.8),
            (side * 0.9, 0.92),
            (0.84, 0.92),
            (0.75, 0.83),
            (0.75, 0.09),
            (0.84, 0),
        ],
        n,
    )
    angle = t[::3]
    points = np.column_stack(
        (2 * np.cos(angle), 2 * np.sin(angle), 1.1 + np.sin(angle * 3) * 0.18)
    )
    before = MeshData(np.vstack((nut.vertices, points)), nut.faces)
    after, info = _repair(
        before, "remove_loose_geometry", "unused_vertices", "unused vertices"
    )
    np.testing.assert_array_equal(nut.vertices, after.vertices)
    np.testing.assert_array_equal(nut.faces, after.faces)
    return {
        **info,
        "id": "loose-vertices",
        "title": "Remove loose vertices",
        "summary": "The dots mark vertices that no triangle uses. Compact the point array and preserve the chamfer and through-bore.",
        "view": [1, -1.5, 1.8],
        "before": _snapshot(
            before, vertices=range(len(nut.vertices), len(before.vertices))
        ),
        "after": _snapshot(after),
    }


def cases():
    """Emit self-contained, JSON-safe pairs. The scratch workspace is disposable."""
    with TemporaryDirectory() as directory:
        yield from _plates(Path(directory))
        yield _rotor(Path(directory))
    yield _fins()
    yield _duct()
    yield _spring()
    yield _nut()
