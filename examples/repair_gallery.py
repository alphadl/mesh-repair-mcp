"""Reproduce three measured geometry repairs on generated meshes using real Blender."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import tempfile

import numpy as np

from agentic_mesh.geometry import Surface
from agentic_mesh.io import load_mesh, save_mesh
from mesh_repair_advanced import MeshData
from mesh_repair_advanced.io import load_mesh as load_snapshot
from mesh_repair_advanced.workspace import WorkspaceManager


def ring(rx, ry, height, center_x=0.0, count=24):
    angle = 2 * np.pi * np.arange(count) / count
    return np.column_stack(
        (center_x + rx * np.cos(angle), ry * np.sin(angle), np.full(count, height))
    )


def ring_mesh(rings, missing=()):
    """Join successive profile rings, going up the outside and down the bore."""
    count = len(rings[0])
    faces = []
    for row in range(len(rings)):
        if row in missing:
            continue
        lower = row * count
        upper = ((row + 1) % len(rings)) * count
        for i in range(count):
            j = (i + 1) % count
            faces.extend(
                ((lower + i, lower + j, upper + j), (lower + i, upper + j, upper + i))
            )
    return MeshData(np.vstack(rings), np.array(faces))


def missing_collar(_directory):
    profile = [
        (1.18, -0.8),
        (1.18, -0.62),
        (0.82, -0.52),
        (0.82, -0.23),
        (0.82, 0.23),
        (0.82, 0.52),
        (1.18, 0.62),
        (1.18, 0.8),
        (0.43, 0.8),
        (0.43, 0.23),
        (0.43, -0.23),
        (0.43, -0.8),
    ]
    rings = [ring(radius, radius, z) for radius, z in profile]
    missing = (3, 9)
    mesh = ring_mesh(rings, missing)
    count = len(rings[0])
    actions = []
    for row in missing:
        a = list(range(row * count, (row + 1) * count))
        b = list(range((row + 1) * count, (row + 2) * count))
        actions.append(
            {"operation": "bridge_boundaries", "parameters": {"loop_a": a, "loop_b": b}}
        )
    return (
        mesh,
        actions,
        {
            "allow_topology_change": True,
            "allow_union": True,
            "max_displacement_ratio": 0.2,
        },
    )


def detached_fragments(_directory):
    plate = ring_mesh(
        [
            ring(1.53, 0.76, -0.14),
            ring(1.53, 0.76, 0.14),
            ring(0.31, 0.31, 0.14, -0.65),
            ring(0.31, 0.31, -0.14, -0.65),
        ]
    )
    chip_vertices = np.array(
        [[0, 0, 0.2], [-0.18, -0.12, -0.07], [0.22, -0.12, -0.08], [0.02, 0.16, -0.06]]
    )
    chip_faces = np.array([[0, 1, 2], [0, 2, 3], [0, 3, 1], [1, 3, 2]])
    vertices, faces = [plate.vertices], [plate.faces]
    for i, (x, y, z, scale) in enumerate(
        [(1.86, 0.58, 0.2, 1.4), (0.74, 1.12, 0.18, 1.0), (-1.68, 0.8, 0.1, 0.85)]
    ):
        faces.append(chip_faces + len(plate.vertices) + i * 4)
        vertices.append(chip_vertices * scale + [x, y, z])
    actions = [
        {
            "operation": "remove_components",
            "parameters": {"component_indices": [1, 2, 3]},
        }
    ]
    return (
        MeshData(np.vstack(vertices), np.vstack(faces)),
        actions,
        {
            "allow_component_removal": True,
            "max_displacement_ratio": 0.4,
        },
    )


def dented_panel(directory):
    columns, rows = 13, 9
    x, y = np.meshgrid(np.linspace(-1.5, 1.5, columns), np.linspace(-1, 1, rows))
    reference = np.column_stack((x.ravel(), y.ravel(), np.zeros(x.size)))
    faces = []
    for j in range(rows - 1):
        for i in range(columns - 1):
            a = j * columns + i
            faces.extend(
                ((a, a + 1, a + columns + 1), (a, a + columns + 1, a + columns))
            )
    reference_path = directory / "reference.npz"
    np.savez(reference_path, vertices=reference, faces=faces)
    vertices = reference.copy()
    vertices[:, 2] = (
        -0.42
        * np.maximum(
            0.0, 1.0 - (vertices[:, 0] / 1.12) ** 2 - (vertices[:, 1] / 0.83) ** 2
        )
        ** 2
    )
    selected = np.flatnonzero(vertices[:, 2] < 0).tolist()
    action = {
        "operation": "project_to_reference",
        "parameters": {
            "region": {"vertex_indices": selected},
            "reference_path": str(reference_path),
            "max_distance": 0.43,
            "blend": 1.0,
        },
    }
    return (
        MeshData(vertices, np.array(faces)),
        [action],
        {"allow_shape_edit": True, "max_displacement_ratio": 0.2},
    )


CASES = [
    ("missing-collar", "Bridge a missing band on a hollow collar", missing_collar),
    (
        "detached-fragments",
        "Remove three marked fragments from a mounting tab",
        detached_fragments,
    ),
    ("dented-panel", "Restore a dent against a known flat panel", dented_panel),
]


def check(condition, message):
    if not condition:
        raise RuntimeError(message)


def save_pair(mesh, directory, stem):
    surface = Surface(mesh.vertices, mesh.faces)
    for extension in ("npz", "obj"):
        filename = directory / f"{stem}.{extension}"
        save_mesh(surface, filename)
        check(
            load_mesh(filename).digest == surface.digest,
            f"Geometry changed reopening {filename.name}",
        )


def measurements(case_id, before, after):
    if case_id == "missing-collar":
        check(
            np.array_equal(before.vertices, after.vertices),
            "Bridge changed ring positions",
        )

        def rows(faces):
            return {tuple(face) for face in np.sort(faces, axis=1)}

        added = rows(after.faces) - rows(before.faces)
        check(
            rows(before.faces) <= rows(after.faces) and len(added) == 96,
            "Bridge did not preserve the original surface",
        )
        # Each new face must stay on the same radius and join adjacent angular samples.
        for triangle in added:
            points = after.vertices[list(triangle)]
            radii = np.linalg.norm(points[:, :2], axis=1)
            sectors = {index % 24 for index in triangle}
            check(
                len(sectors) == 2
                and (max(sectors) - min(sectors)) in (1, 23)
                and np.allclose(radii, radii[0])
                and np.ptp(points[:, 2]) > 0.45,
                "Bridge crossed the bore or spanned unrelated ring sectors",
            )
        return {
            "added_band_faces": len(added),
            "original_faces_preserved": len(before.faces),
            "through_bore_preserved": True,
        }
    if case_id == "detached-fragments":
        # The final twelve rows are the four triangles of each authored fragment.
        check(
            np.array_equal(after.faces, before.faces[:-12])
            and np.array_equal(after.vertices, before.vertices[:-12]),
            "Removing marked fragments changed the mounting tab",
        )
        return {
            "plate_faces_preserved": len(after.faces),
            "fragment_faces_removed": 12,
            "through_hole_preserved": True,
        }
    moved = before.vertices[:, 2] < 0
    check(
        np.array_equal(before.faces, after.faces)
        and np.array_equal(before.vertices[~moved], after.vertices[~moved]),
        "Projection changed the grid or the region outside the dent",
    )
    deviation = float(np.abs(after.vertices[:, 2]).max())
    check(deviation < 1e-6, "Projected patch missed the known reference plane")
    return {
        "max_depth_before": float(-before.vertices[:, 2].min()),
        "max_depth_after": deviation,
        "vertices_projected": int(moved.sum()),
        "untouched_vertices": int((~moved).sum()),
    }


def run_case(case_id, title, factory, directory, blender):
    directory.mkdir()
    before, actions, policy = factory(directory)
    save_pair(before, directory, "before")
    source = directory / "before.npz"
    original_hash = hashlib.sha256(source.read_bytes()).hexdigest()
    with tempfile.TemporaryDirectory(prefix="mesh-gallery-") as scratch:
        manager = WorkspaceManager(
            Path(scratch) / "sessions", blender_executable=blender
        )
        opened = manager.open(source, backend="blender", policy=policy)
        sid = opened["session_id"]
        baseline = manager.inspect(sid)["diagnostics"]
        if len(actions) == 1:
            edit = manager.apply(sid, **actions[0], expected_version=0)
        else:
            edit = manager.apply_batch(sid, actions, expected_version=0)
        check(edit["result"]["status"] != "failed", f"{case_id}: {edit['event']}")
        reviewed = manager.inspect(sid)
        version = reviewed["version"]
        verified = manager.verify(
            sid,
            expected_version=version,
            options={
                "require_closed": case_id != "dented-panel",
                "expected_components": 1,
            },
        )
        check(
            all(
                individual["status"] == "pass"
                for name, individual in verified["verification"]["checks"].items()
                if name != "self_intersections"
            )
            and verified["verification"]["status"] != "fail",
            f"{case_id}: independent geometry checks {verified['verification']['checks']}",
        )
        export = Path(scratch) / "candidate.npz"
        result = manager.export(
            sid, export, expected_version=version, accept_needs_review=True
        )
        after = load_snapshot(export)
        check(
            after.fingerprint() == reviewed["fingerprint"],
            "Export differs from reviewed version",
        )
        save_pair(after, directory, "after")
        extra = measurements(case_id, before, after)
    check(
        original_hash == hashlib.sha256(source.read_bytes()).hexdigest(),
        "Input asset changed",
    )
    keys = [
        "num_vertices",
        "num_faces",
        "num_components",
        "boundary_edges",
        "non_manifold_edges",
    ]
    return {
        "id": case_id,
        "title": title,
        "operation": actions[0]["operation"],
        "before": {key: baseline[key] for key in keys},
        "after": {key: reviewed["diagnostics"][key] for key in keys},
        "measurements": extra,
        "geometry_status": result["status"],
        "verification": verified["verification"]["status"],
        "verification_checks": {
            name: individual["status"]
            for name, individual in verified["verification"]["checks"].items()
        },
        "obj_sha256": {
            stem: hashlib.sha256((directory / f"{stem}.obj").read_bytes()).hexdigest()
            for stem in ("before", "after")
        },
        "output_fingerprint": reviewed["fingerprint"],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "output", type=Path, help="New directory for OBJ/NPZ pairs and measurements"
    )
    parser.add_argument(
        "--blender",
        type=Path,
        default=None,
        help="Blender executable (otherwise searched on PATH)",
    )
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    cases = [
        run_case(key, title, factory, output / key, args.blender)
        for key, title, factory in CASES
    ]
    manifest = {
        "cases": cases,
        "units": "Fixture coordinates; no physical unit is assumed.",
    }
    (output / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    print(output / "manifest.json")


if __name__ == "__main__":
    main()
