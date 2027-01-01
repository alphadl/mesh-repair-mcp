"""Reproduce held-back format issues and independently audit saved changes to vertex positions."""
from concurrent.futures import ThreadPoolExecutor
import argparse
import json
from pathlib import Path
import sys
import tempfile

import igl
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from run import MANIFEST, fetch, measure, require, validate
sys.path.insert(0, str(HERE.parent / "generated"))
from geometry_trial import Asset, compare_geometry, manifold
from untangle_trial import grouped, fidelity, intersections


def verify_move(source, render, geometry, row):
    original, saved = Asset(source.read_bytes()), Asset(render.read_bytes())
    textures = original.textures(fix=True)
    require(textures == saved.textures() and len(textures) == row["images"], "image content changed")
    for key in ("materials", "images", "textures", "samplers", "nodes", "scenes"):
        require(original.header.get(key) == saved.header.get(key), "metadata changed: " + key)
    require(original.attrs.keys() == saved.attrs.keys() and
            all(original.attrs[k].tobytes() == saved.attrs[k].tobytes()
                for k in original.attrs if k != "POSITION"), "render attributes changed")
    limits = fidelity(original, saved)
    passed = not limits["over_limit_faces"]
    require(passed == row["fidelity"]["passes"]
            and len(limits["over_limit_faces"]) == row["fidelity"]["over_limit_faces"],
            "fidelity check disagrees")
    a, b, old_groups = grouped(original)
    points, faces, groups = grouped(saved)
    require(len(np.unique(np.column_stack([old_groups, groups]), axis=0)) == len(points) == len(a),
            "seam groups changed")
    ext = saved.header["meshes"][0]["extensions"]["EXT_mesh_manifold"]
    mapped = manifold(saved) if "mergeIndices" in ext else saved.faces.ravel()
    solid = compare_geometry(saved, geometry.read_bytes(), mapped)
    require(solid["vertices"] == len(points) and igl.is_edge_manifold(faces)[0]
            and igl.is_vertex_manifold(faces).all() and np.all(igl.doublearea(points, faces) > 0),
            "degenerate or nonmanifold geometry")
    initial = intersections(a, b)
    remaining = intersections(points, faces)
    require(remaining == 0 and initial == row["before_pairs"], "CGAL intersection mismatch")
    return dict(cgal_before=initial, cgal_after=remaining, images_checked=len(textures),
                limits_pass=passed, max_normal_angle=limits["max_normal_angle"])


def check(row, directory, launcher):
    spec = MANIFEST["rows"][row["id"]]
    dest = directory / f"{spec['id']:03}.json"
    require(not dest.exists(), f"refusing to overwrite {dest}")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        source = root / f"{row['id']:03}.glb"
        fetch(spec, source)
        repeated = measure(spec, source, root, launcher)
        require(repeated == row, f"replay drift {row['id']}")
        evidence = dict(id=spec["id"], sha256=spec["sha256"], assets=row["assets"])
        if row["untangle"] in ("repaired", "needs_review"):
            prefix = "review-" if row["untangle"] == "needs_review" else ""
            render = root / "out" / (prefix + "render.glb")
            geometry = root / "out" / (prefix + "geometry.glb")
            evidence.update(verify_move(source, render, geometry, row))
        if row["status"] == "format_review":
            evidence["source_validation"] = validate([source])[source.name]
        directory.mkdir(parents=True, exist_ok=True)
        dest.write_text(json.dumps(evidence, sort_keys=True, allow_nan=False) + "\n", encoding="utf8")
        return spec["id"]


def needed(row):
    return row["untangle"] in ("repaired", "needs_review") or row["status"] == "format_review"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--jobs", type=int, default=1)
    parser.add_argument("--launcher", default="mesh-repair-mcp")
    args = parser.parse_args()
    rows = [json.loads(p.read_bytes()) for p in sorted(args.results.glob("*.json"))]
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        for i in pool.map(lambda row: check(row, args.output, args.launcher), filter(needed, rows)):
            print(i, flush=True)
