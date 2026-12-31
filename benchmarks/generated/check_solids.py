"""Read back the ready pairs independently with Trimesh, without mesh processing."""

import argparse
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
import trimesh


def read(file, digest):
    if sha256(file.read_bytes()).hexdigest() != digest:
        raise ValueError(f"Hash mismatch for {file.name}")
    scene = trimesh.load_scene(file, process=False, skip_materials=True)
    if len(scene.geometry) != 1 or len(scene.graph.nodes_geometry) != 1:
        raise ValueError("Expected a single instance")
    return scene.to_geometry()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--originals", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    ledger = Path(__file__).with_name("geometry-0.13.0.json").read_text(encoding="utf-8").encode("utf-8")
    records = []
    for item in json.loads(ledger)["rows"]:
        if not item["geometry"]:
            continue
        key = f"{item['id']:03}"
        source = read(args.originals / (key + ".glb"), item["source_sha256"])
        saved = read(args.work / key / "geometry.glb", item["geometry"]["sha256"])
        if not (saved.is_watertight and saved.is_winding_consistent
                and len(saved.faces) == item["geometry"]["faces"]
                and np.array_equal(source.triangles, saved.triangles)):
            raise ValueError("Geometry mismatch " + key)
        extent = saved.extents
        records.append(dict(id=item["id"], faces=len(saved.faces),
                            world_bounds_extent=extent.tolist(),
                            shortest_over_longest=float(extent.min() / extent.max()),
                            indexed_boundary_before=int(np.count_nonzero(np.bincount(
                                source.edges_unique_inverse) == 1)),
                            watertight=True, winding_consistent=True, same_triangles=True))
    data = dict(trimesh=trimesh.__version__, ledger_sha256=sha256(ledger).hexdigest(), rows=records)
    if len(records) != 25 or sum(r["indexed_boundary_before"] for r in records) != 435426:
        raise ValueError("Unexpected totals")
    with args.output.open("x") as out:
        json.dump(data, out, indent=2)
        out.write("\n")
    print(len(records), "ready pairs checked")
    print("Shortest extent < 0.2% of longest", [r["id"] for r in records if r["shortest_over_longest"] < .002])


if __name__ == "__main__":
    main()
