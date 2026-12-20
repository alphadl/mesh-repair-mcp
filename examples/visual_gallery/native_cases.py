"""Build inputs with --inputs-only, or measure both operations with the native ABI.

    python examples/visual_gallery/native_cases.py native-inputs --inputs-only
    python examples/visual_gallery/native_cases.py native-results

Use fresh directories. Full runs require compatible pymeshutils and MeshLib builds.
The explanatory SVGs are schematics independent of this generator.
"""

import argparse
import json
from pathlib import Path

import numpy as np

from agentic_mesh.geometry import Surface
from agentic_mesh.io import save_mesh
from mesh_repair_advanced import (
    BackendUnavailable,
    MeshData,
    RepairPolicy,
    RepairSession,
)
from mesh_repair_advanced.backends.numpy_backend import NumpyBackend


def _nested_cubes():
    # Two outward-facing solids. Only the outer one belongs to this part.
    corners = np.array([(x, y, z) for z in (-1, 1) for y in (-1, 1) for x in (-1, 1)])
    quads = [
        (0, 2, 3, 1),
        (4, 5, 7, 6),
        (0, 1, 5, 4),
        (1, 3, 7, 5),
        (3, 2, 6, 7),
        (2, 0, 4, 6),
    ]
    faces = np.array([tri for a, b, c, d in quads for tri in [(a, b, c), (a, c, d)]])
    return MeshData(np.vstack([corners, 0.4 * corners]), np.vstack([faces, faces + 8]))


def _short_edge():
    # Subdivide one edge on both adjacent faces of a regular unit tetrahedron.
    height = np.sqrt(3) / 2
    points = [
        (0, 0, 0),
        (1, 0, 0),
        (0.5, height, 0),
        (0.5, height / 3, np.sqrt(2 / 3)),
        (0.08, 0, 0),
    ]
    return MeshData(
        points, [(0, 2, 4), (4, 2, 1), (0, 4, 3), (4, 1, 3), (1, 2, 3), (0, 3, 2)]
    )


def _measure(mesh, parameters):
    stats = NumpyBackend().inspect(mesh)
    if not (
        stats["is_closed"] and stats["is_manifold"] and stats["winding_consistent"]
    ):
        raise ValueError("Expected a consistently wound, closed manifold")
    if "length_threshold" not in parameters:
        return stats["num_components"]
    faces = mesh.faces
    edges = np.vstack((faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]))
    a, b = np.unique(np.sort(edges, axis=1), axis=0).T
    lengths = np.linalg.norm(mesh.vertices[a] - mesh.vertices[b], axis=1)
    return int(np.count_nonzero(lengths < parameters["length_threshold"]))


def _snapshot(mesh):
    return {"vertices": mesh.vertices.tolist(), "faces": mesh.faces.tolist()}


def fixtures():
    """Return synthetic source geometry and launch settings without native imports."""
    for operation, title, source, params, policy, summary in [
        (
            "remove_nested_shells",
            "Remove a nested shell",
            _nested_cubes(),
            {},
            {"allow_component_removal": True, "max_displacement_ratio": 0.20},
            "Only the outer cube is wanted. Never discard a designed cavity wall.",
        ),
        (
            "collapse_short_edges",
            "Collapse a short edge",
            _short_edge(),
            {"length_threshold": 0.1},
            {},
            "The extra vertex splits a unit edge into lengths 0.08 and 0.92. Check all edges after the edit.",
        ),
    ]:
        yield {
            "id": operation.replace("_", "-"),
            "title": title,
            "tool": "mesh_apply",
            "operation": operation,
            "view": [3, -5, 3],
            "summary": summary,
            "before": _snapshot(source),
            "recipe": {
                "backend": "native",
                "operation": operation,
                "parameters": params,
                "policy": {"require_closed": True, **policy},
            },
        }


def cases():
    """Reject a failed native operation rather than publishing unchanged inputs."""
    for item in fixtures():
        recipe = item["recipe"]
        params = recipe["parameters"]
        source = MeshData(**item["before"])
        session = RepairSession(
            source, backend="native", policy=RepairPolicy(**recipe["policy"])
        )
        event = session.apply(item["operation"], params)
        if event["status"] != "accepted" or not event["changed"]:
            raise ValueError(f"{item['operation']} failed: {event.get('reasons')}")
        result = session.mesh
        before, after = (_measure(m, params) for m in (source, result))
        if item["operation"] == "collapse_short_edges":
            if (before, after) != (1, 0) or len(result.faces) != 4:
                raise ValueError(
                    "Expected one short edge to collapse on the tetrahedron"
                )
            unit = "short edge"
        else:
            if (before, after) != (2, 1) or {tuple(v) for v in result.vertices} != {
                tuple(v) for v in source.vertices[:8]
            }:
                raise ValueError("Expected the eight outer corners to survive")
            unit = "closed shell"
        recipe["measurements"] = {
            "metric": unit + " count",
            "before": before,
            "after": after,
        }
        yield {
            **item,
            "after": _snapshot(result),
            "beforeLabel": f"{before} {unit}" + ("" if before == 1 else "s"),
            "afterLabel": f"{after} {unit}" + ("" if after == 1 else "s"),
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--inputs-only", action="store_true")
    args = parser.parse_args()
    try:
        samples = list(fixtures() if args.inputs_only else cases())
    except BackendUnavailable as exc:
        parser.error(f"{exc} Use --inputs-only for source geometry.")
    args.out.mkdir(parents=True, exist_ok=False)
    for item in samples:
        folder = args.out / item["id"]
        for side in ("before", "after"):
            if side in item:
                model = item[side]
                save_mesh(
                    Surface(model["vertices"], model["faces"]), folder / f"{side}.obj"
                )
        (folder / "recipe.json").write_text(
            json.dumps(item["recipe"], indent=2, allow_nan=False) + "\n",
            encoding="utf-8",
        )


if __name__ == "__main__":
    main()
