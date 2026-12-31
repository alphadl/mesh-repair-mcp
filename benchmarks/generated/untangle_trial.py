"""Replay the preselected 0.13 seam cohort with opt-in local intersection repair."""

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from contextlib import nullcontext
from importlib.metadata import version
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import igl
from igl.copyleft.cgal import remesh_self_intersections
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from geometry_trial import Asset, REV, compare_geometry, digest, inputs, manifold, require
from untangle_views import compare


def inventory():
    base = (HERE / "geometry-0.13.0.json").read_text(encoding="utf-8").encode("utf-8")
    ledger = json.loads(base)
    require(ledger["revision"] == REV and ledger["package"] == "0.13.0", "wrong baseline")
    records = []
    for spec, old in zip(inputs(HERE), ledger["rows"], strict=True):
        require(spec["id"] == old["id"] and spec["sha256"] == old["source_sha256"]
                and spec["bucket"] == old["bucket"], "input ledger mismatch")
        if spec["bucket"] == "screened":
            require(old["status"] == "ready" or old["blockers"] == ["self_intersections_fail"],
                    "unexpected baseline outcome")
            records.append((spec, old))
    require(Counter(old["status"] for _, old in records) == {"ready": 25, "failed": 12},
            "incomplete cohort")
    return records, digest(base)


def grouped(asset):
    points, groups = np.unique(asset.points, axis=0, return_inverse=True)
    groups = groups.ravel()
    return points.astype(float), groups[asset.faces].astype(np.int64), groups


def intersections(points, faces):
    pairs = remesh_self_intersections(points, faces, detect_only=True, first_only=False, cutoff=1000)[2]
    unique = {tuple(sorted(pair)) for pair in pairs}
    require(len(unique) == len(pairs), "repeated CGAL pair")
    return len(unique)


def frame(triangles):
    # QR removes each face's rigid motion. Use the signed normals separately.
    edges = triangles[:, 1:] - triangles[:, :1]
    return np.cross(edges[:, 0], edges[:, 1]), np.linalg.qr(edges.swapaxes(1, 2), mode="r")


def fidelity(before, saved):
    """Evaluate the actual float32 export against the original GLB in double precision."""
    require(np.array_equal(before.faces, saved.faces), "render indices changed")
    a, b = before.points.astype(float), saved.points.astype(float)
    require(a.shape == b.shape, "render vertex count changed")
    shift = np.linalg.norm(b - a, axis=1) / np.linalg.norm(np.ptp(a, axis=0))
    ids = np.flatnonzero(np.any(shift[before.faces] != 0, axis=1))
    require(len(ids), "claimed a repair without moving a vertex")
    triangles = before.faces[ids]
    n0, start = frame(a[triangles])
    n1, end = frame(b[triangles])
    angles = np.degrees(np.arctan2(np.linalg.norm(np.cross(n0, n1), axis=1), (n0 * n1).sum(axis=1)))
    require(np.all(angles < 90), "face flipped or degenerated")
    stretch = np.linalg.svd(end @ np.linalg.inv(start), compute_uv=False)
    over = ((angles > 30) | (stretch[:, 0] > 1.25) | (stretch[:, 1] < 0.80)
            | (shift[triangles].max(axis=1) > 0.001))
    return dict(changed_positions=len(np.unique(a[shift > 0], axis=0)), changed_triangles=len(ids),
                max_displacement_relative=float(shift.max()), max_normal_angle=float(angles.max()),
                stretch_min=float(stretch.min()), stretch_max=float(stretch.max()),
                over_limit_faces=ids[over].tolist())


def verify_pair(before, render, geometry, source_groups):
    """Read GLB bytes without the package reader. Independently decode both image payloads."""
    saved = Asset(render)
    textures = before.textures(fix=True)
    require(textures == saved.textures() and len(textures) == 2, "image bytes or pixels changed")
    for field in ("materials", "textures", "images", "samplers", "nodes", "scenes"):
        require(before.header.get(field) == saved.header.get(field), f"changed {field}")
    # The output can select a new POSITION accessor while retaining the source buffer.
    original = before.header["meshes"][0]["primitives"][0]
    current = saved.header["meshes"][0]["primitives"][0]
    attrs = dict(current["attributes"], POSITION=original["attributes"]["POSITION"])
    require(original == dict(current, attributes=attrs)
            and np.array_equal(before.faces, saved.faces)
            and before.attrs.keys() == saved.attrs.keys()
            and all(before.attrs[k].tobytes() == saved.attrs[k].tobytes()
                    for k in before.attrs if k != "POSITION"), "material, index or attribute drift")
    # The original coincident groups must map one-to-one onto the new groups.
    points, faces, groups = grouped(saved)
    require(len(np.unique(np.column_stack([source_groups, groups]), axis=0))
            == len(np.unique(source_groups)) == len(points), "split or coalesced a seam")
    solid = compare_geometry(saved, geometry, manifold(saved))
    # compare_geometry checks every oriented corner, connectivity and directed edge.
    require(solid["vertices"] == len(points) and igl.is_edge_manifold(faces)[0]
            and igl.is_vertex_manifold(faces).all() and np.all(igl.doublearea(points, faces) > 0),
            "non-manifold or degenerate output")
    count = intersections(points, faces)
    require(count == 0, "intersection in reloaded pair")
    return saved, count, len(textures)


def evaluate(job):
    from mesh_repair_advanced.glb import run_glb

    spec, old, source, folder = job
    raw = source.read_bytes()
    require(digest(raw) == spec["sha256"] and len(raw) == spec["size"], "source mismatch")
    before = Asset(raw)
    points, faces, source_groups = grouped(before)
    count = intersections(points, faces)
    require(count == old["intersections"]["violation_count_at_least"], "baseline CGAL mismatch")
    report = run_glb(source, folder, geometry_copy=True, fix_image_types=True, untangle=True)
    require(digest(source.read_bytes()) == spec["sha256"] == report["source_sha256"], "source changed")
    pair = report["geometry_copy"]
    result = pair["untangle"]
    row = dict(id=spec["id"], model=spec["model"], source_sha256=spec["sha256"],
               baseline=old["status"], status="withheld", before_pairs=count, after_pairs=None,
               faces=len(faces), images=0, metrics=None, render_sha256=None, geometry_sha256=None)
    if not (pair.get("geometry_path") or pair.get("review_geometry_path")):
        # A declaration-only render is permissible if it exactly matches the prior export.
        emitted = set(folder.rglob("*.glb"))
        declaration = folder / "render.glb"
        require(count and pair["status"] != "ready" and pair["blockers"]
                and (not emitted or (emitted == {declaration} and not declaration.is_symlink()
                     and digest(declaration.read_bytes()) == old["render"]["sha256"])),
                "lost a control or exposed a rejected repair")
        row["blockers"] = pair["blockers"]
        return row, None

    review = pair["status"] == "needs_review"
    prefix = "review_" if review else ""
    expected = set()
    payload = {}
    for role in ("geometry", "render"):
        key = prefix + role
        path = folder / (key.replace("_", "-") + ".glb")
        other = ("" if review else "review_") + role
        require(pair[key + "_path"] == str(path) and not pair.get(other + "_path")
                and not path.is_symlink(), "incorrect publication path")
        payload[role] = path.read_bytes()
        row[role + "_sha256"] = digest(payload[role])
        require(row[role + "_sha256"] == pair[key + "_sha256"], "output digest mismatch")
        expected.add(path)
    require(set(folder.rglob("*.glb")) == expected, "unexpected GLB output")
    verification = pair["verification"]
    checks = verification["self_intersections"]
    require(verification["sha256"] == row["geometry_sha256"]
            and verification["vertex_links"]["status"] == "pass" and checks["search_complete"]
            and checks["coverage"] == "complete_float" and checks["status"] == "pass"
            and checks["violation_count"] == checks["uncertain_pairs"] == 0,
            "incomplete package verification")
    saved, row["after_pairs"], row["images"] = verify_pair(
        before, payload["render"], payload["geometry"], source_groups)
    if not count:
        require(old["status"] == pair["status"] == "ready" and result["status"] == "not_needed"
                and all(row[k + "_sha256"] == old[k]["sha256"] for k in payload),
                "control no longer byte-identical")
        row["status"] = "unchanged"
        return row, None

    metrics = row["metrics"] = fidelity(before, saved)
    for k in ("changed_positions", "changed_triangles", "max_displacement_relative",
              "max_normal_angle", "stretch_min", "stretch_max"):
        require(np.isclose(metrics[k], result["metrics"][k], rtol=1e-6, atol=1e-10),
                f"inconsistent reported metric {k}")
    require(result["cgal_clear"] and result["before_pairs"] == count and result["after_pairs"] == 0
            and len(metrics["over_limit_faces"]) == result["metrics"]["over_limit_faces"]
            and review == bool(metrics["over_limit_faces"])
            and pair["status"] == ("needs_review" if review else "ready")
            and result["status"] == ("needs_review" if review else "repaired"),
            "fidelity gate mismatch")
    row["status"] = "review" if review else "verified"
    return row, Path(pair[prefix + "render_path"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--originals", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--work", type=Path, help="Keep all GLBs and views in a fresh local directory")
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--blender", default="blender")
    args = parser.parse_args()
    records, ledger_hash = inventory()
    require(not args.output.exists() and args.workers > 0, "use fresh output and positive worker count")
    if args.work:
        args.work.mkdir()
    with (nullcontext(args.work) if args.work else TemporaryDirectory()) as name:
        base, work = args.originals.resolve(), Path(name).resolve()
        jobs = [(spec, old, base / f"{spec['id']:03}.glb", work / f"{spec['id']:03}") for spec, old in records]
        rows, renders = [], []
        with ProcessPoolExecutor(args.workers) as pool:
            for job, (row, saved) in zip(jobs, pool.map(evaluate, jobs), strict=True):
                print(f"{row['id']:03}", row["status"], row["before_pairs"], row["after_pairs"], flush=True)
                rows.append(row)
                if saved:
                    renders.append((job[2], saved, row))
        blender = compare(args.blender, renders, work) if renders else None
        for row, (_, _, source, _) in zip(rows, jobs, strict=True):
            require(digest(source.read_bytes()) == row["source_sha256"], "source drift")
    from untangle_recount import summarize

    data = dict(protocol="untangle-v1", revision=REV, ledger_sha256=ledger_hash,
                package=version("mesh-repair-mcp"), numpy=np.__version__, scipy=version("scipy"),
                pillow=version("Pillow"), libigl=version("libigl"), threadpoolctl=version("threadpoolctl"),
                blender=blender, rows=rows)
    data["summary"] = summarize(data)
    with args.output.open("x") as stream:
        json.dump(data, stream, indent=2, allow_nan=False)
        stream.write("\n")
    print(json.dumps(data["summary"], indent=2))


if __name__ == "__main__":
    main()
