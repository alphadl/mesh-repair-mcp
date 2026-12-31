"""Validate the pinned 100 GLBs against the geometry-copy workflow, independently of its reader.

Run with a fresh temporary work directory. Only derived evidence is written to
the requested output. No generated meshes or renderings belong in the repository.
"""

import argparse
import base64
from collections import Counter
from contextlib import nullcontext
from concurrent.futures import ProcessPoolExecutor, as_completed
from hashlib import sha256
from importlib.metadata import version as package_version
from io import BytesIO
import json
from pathlib import Path
import struct
import subprocess
from tempfile import TemporaryDirectory

import numpy as np
import PIL
from PIL import Image


HERE = Path(__file__).resolve().parent
REV = "7ccea51c54a516056d45e089d0436b39dd7d8dd0"


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(data):
    return sha256(data).hexdigest()


def inputs(folder):
    specs = json.loads((folder / "results.json").read_text())
    links = json.loads((folder / "vertex-links.json").read_text())
    require(specs["revision"] == links["revision"] == REV, "corpus revision changed")
    rows = specs["native"]
    require(len(rows) == len(links["rows"]) == 100, "incomplete inventory")
    for i, (row, link) in enumerate(zip(rows, links["rows"])):
        require(i == row["id"] == link["id"] and row["sha256"] == link["sha256"], "source drift")
        # These are pre-existing screening buckets, not ground truth.
        pos = row["positions"]
        bucket = "other"
        if row["indexed"]["boundary"] and pos["boundary"] == 0:
            clean = link["positions"] == 0 and all(
                pos[k] == 0 for k in ("nonmanifold", "winding", "duplicates", "degenerate")
            )
            bucket = "screened" if clean else "residual"
        row["bucket"] = bucket
    require(Counter(r["bucket"] for r in rows) == {"screened": 37, "residual": 15, "other": 48},
            "unexpected screening breakdown")
    return rows


class Asset:
    """Small raw reader for this corpus only. Reject transforms instead of ignoring them."""

    def __init__(self, data):
        magic, ver, size, n, kind = struct.unpack_from("<4sIII4s", data)
        length, tag = struct.unpack_from("<I4s", data, 20 + n)
        require((magic, ver, size, kind, tag) == (b"glTF", 2, len(data), b"JSON", b"BIN\0")
                and 28 + n + length == size and not (n % 4 or length % 4), "bad GLB")
        h = self.header = json.loads(data[20:20 + n])
        self.binary = memoryview(data)[28 + n:]
        buf, = h["buffers"]
        require("uri" not in buf and 0 <= length - buf["byteLength"] <= 3, "unexpected buffer")
        scene, = h["scenes"]
        root, = scene["nodes"]
        require(h.get("scene", 0) == 0, "unexpected default scene")
        seen = set()
        while True:
            require(0 <= root < len(h["nodes"]) and root not in seen, "invalid node")
            seen.add(root)
            node = h["nodes"][root]
            require(not {"matrix", "rotation", "translation", "scale"}.intersection(node),
                    "nonidentity transform outside pinned trial")
            if "mesh" in node:
                require(node["mesh"] == 0 and not node.get("children"), "unexpected mesh instance")
                break
            root, = node["children"]
        require(len(seen) == len(h["nodes"]), "unused nodes")
        mesh, = h["meshes"]
        primitive, = mesh["primitives"]
        require(primitive.get("mode", 4) == 4, "not triangles")
        self.attrs = {k: self.array(v) for k, v in primitive["attributes"].items()}
        self.points = self.attrs["POSITION"]
        self.faces = self.array(primitive["indices"]).reshape(-1, 3)
        require(self.faces.dtype.kind == "u" and self.faces.max() < len(self.points)
                and self.points.shape[1] == 3 and self.points.dtype == "<f4"
                and all(len(a) == len(self.points) and np.isfinite(a).all() for a in self.attrs.values()),
                "invalid indices or attributes")

    def view(self, idx):
        require(0 <= idx < len(self.header["bufferViews"]), "invalid view index")
        view = self.header["bufferViews"][idx]
        begin = view.get("byteOffset", 0)
        end = begin + view["byteLength"]
        require(view["buffer"] == 0 and 0 <= begin < end <= self.header["buffers"][0]["byteLength"],
                "out-of-range view")
        return self.binary[begin:end]

    def array(self, idx):
        require(0 <= idx < len(self.header["accessors"]), "invalid accessor index")
        a = self.header["accessors"][idx]
        require("sparse" not in a and not a.get("normalized"), "unexpected accessor")
        width = {"VEC3": 3, "VEC2": 2, "SCALAR": 1}[a["type"]]
        dtype = np.dtype({5126: "<f4", 5125: "<u4", 5123: "<u2", 5121: "u1"}[a["componentType"]])
        data = self.view(a["bufferView"])
        view = self.header["bufferViews"][a["bufferView"]]
        stride = view.get("byteStride", width * dtype.itemsize)
        return np.ndarray((a["count"], width), dtype, data, a.get("byteOffset", 0),
                          (stride, dtype.itemsize))

    def textures(self, fix=False):
        """Independently decode all original and saved images. Normalize only type declarations."""
        evidence = []
        for image in self.header.get("images", []):
            if "uri" in image:
                prefix, encoded = image["uri"].split(",", 1)
                require(prefix.startswith("data:image/") and prefix.endswith(";base64"),
                        "external image")
                payload = base64.b64decode(encoded, validate=True)
                declared = prefix[5:-7]
            else:
                payload = self.view(image["bufferView"])
                declared = image["mimeType"]
            with Image.open(BytesIO(payload)) as picture:
                picture.load()
                actual = Image.MIME[picture.format]
                evidence.append(dict(payload=digest(payload), rgba=digest(picture.convert("RGBA").tobytes()),
                                     size=list(picture.size), mime=actual))
            if declared != actual:
                require(fix and (declared, actual) == ("image/png", "image/jpeg")
                        and "uri" in image, "unexpected image type")
                image["uri"] = "data:image/jpeg;base64," + encoded
        return evidence


def manifold(asset):
    """Rebuild the sparse extension indices directly from their two views."""
    h = asset.header
    mesh = h["meshes"][0]
    primitive = mesh["primitives"][0]
    ext = mesh["extensions"]["EXT_mesh_manifold"]
    target = ext["manifoldPrimitive"]
    require(target["attributes"] == {"POSITION": primitive["attributes"]["POSITION"]}
            and target.get("mode", 4) == 4, "invalid manifold view")
    indices = asset.array(ext["mergeIndices"]).ravel()
    values = asset.array(ext["mergeValues"]).ravel()
    base = h["accessors"][primitive["indices"]]
    overlay = h["accessors"][target["indices"]]
    sparse = overlay["sparse"]
    require(overlay["bufferView"] == base["bufferView"]
            and overlay.get("byteOffset", 0) == base.get("byteOffset", 0)
            and overlay["componentType"] == base["componentType"]
            and overlay["count"] == base["count"]
            and sparse["count"] == len(indices) == len(values)
            and indices[-1] < asset.faces.size and values.max() < len(asset.points)
            and (indices[:-1] < indices[1:]).all(), "invalid sparse indices")
    for which, expected, code in (("indices", indices, sparse["indices"]["componentType"]),
                                  ("values", values, overlay["componentType"])):
        info = sparse[which]
        view = asset.view(info["bufferView"])
        dtype = {5121: "u1", 5123: "<u2", 5125: "<u4"}[code]
        actual = np.frombuffer(view, dtype=dtype, count=len(expected), offset=info.get("byteOffset", 0))
        require(np.array_equal(actual, expected), "sparse overlay and explicit mapping disagree")
    mapped = asset.faces.copy().ravel()
    mapped[indices] = values
    require(np.array_equal(asset.points[mapped], asset.points[asset.faces.ravel()]),
            "manifold mapping changed positions")
    return mapped


def compare_render(before, data, solid):
    after = Asset(data)
    textures = before.textures(fix=True)
    require(textures == after.textures(), "embedded image bytes or pixels changed")
    require(np.array_equal(before.faces, after.faces) and before.attrs.keys() == after.attrs.keys()
            and all(np.array_equal(v, after.attrs[k]) for k, v in before.attrs.items()),
            "render indices, vertices, normals or UVs changed")
    mapped = manifold(after) if solid else None
    if solid:
        # Remove only the added extension and its appended data declarations.
        h = after.header
        ext = h["meshes"][0].pop("extensions")
        require(set(ext) == {"EXT_mesh_manifold"}, "unexpected mesh extensions")
        h["extensionsUsed"].remove("EXT_mesh_manifold")
        if not h["extensionsUsed"]:
            del h["extensionsUsed"]
        del h["accessors"][-3:]
        del h["bufferViews"][-2:]
        h["buffers"][0]["byteLength"] = before.header["buffers"][0]["byteLength"]
    require(before.binary == after.binary[:len(before.binary)] and before.header == after.header,
            "unexpected change to original BIN payload or metadata")
    return dict(sha256=digest(data), attributes=sorted(before.attrs), textures=textures), mapped


def compare_geometry(before, data, mapped):
    after = Asset(data)
    require(set(after.attrs) == {"POSITION"}
            and not any(after.header.get(k) for k in ("materials", "textures", "images", "samplers")),
            "geometry-only copy carries appearance")
    require(before.faces.shape == after.faces.shape, "face count changed")
    for i in range(0, len(before.faces), 65536):
        chunk = slice(i, i + 65536)
        require(np.array_equal(before.points[before.faces[chunk]], after.points[after.faces[chunk]]),
                "world-space triangle positions or corner order changed")
    pairs = np.unique(mapped.astype(np.int64) * len(after.points) + after.faces.ravel())
    require(len(pairs) == len(np.unique(mapped)) == len(np.unique(after.faces)) == len(after.points),
            "extension and detached geometry have different connectivity")
    # Every directed edge must occur once and have one opposite edge.
    f = after.faces.astype(np.int64).ravel()
    g = np.roll(after.faces, -1, axis=1).ravel()
    directed = np.sort(f * len(after.points) + g)
    require((directed[1:] != directed[:-1]).all() and (f != g).all()
            and np.array_equal(directed, np.sort(g.astype(np.int64) * len(after.points) + f)),
            "unpaired or multiply covered edge")
    return dict(sha256=digest(data), faces=len(after.faces), vertices=len(after.points))


def evaluate(spec, originals, work):
    from mesh_repair_advanced.glb import run_glb

    idx = spec["id"]
    source = originals / f"{idx:03}.glb"
    folder = work / f"{idx:03}"
    raw = source.read_bytes()
    require(len(raw) == spec["size"] and digest(raw) == spec["sha256"], "wrong source")
    result = run_glb(source, folder, geometry_copy=True, fix_image_types=True)
    require(digest(source.read_bytes()) == spec["sha256"] == result["source_sha256"], "source modified")
    report = result["geometry_copy"]
    status = report["status"]
    render = report.get("render_path")
    geometry = report.get("geometry_path")
    require(status in ("ready", "needs_review", "failed") and bool(geometry) == (status == "ready")
            and (not geometry or render), "incorrect publication policy")
    expected = {Path(p) for p in (render, geometry) if p}
    require(all(p.parent == folder and p.is_file() and not p.is_symlink() for p in expected)
            and set(folder.rglob("*.glb")) == expected, "unexpected file publication")
    before = Asset(raw)
    require(len(before.points) == spec["indexed"]["vertices"]
            and len(before.faces) == spec["indexed"]["faces"], "baseline dimensions changed")
    row = dict(id=idx, model=spec["model"], bucket=spec["bucket"], source_sha256=spec["sha256"],
               status=status, blockers=report["blockers"], seams=report["seams"], render=None, geometry=None)
    verification = report.get("verification")
    if verification:
        checks = verification["self_intersections"]
        row["intersections"] = {k: checks[k] for k in
                                ("status", "coverage", "search_complete", "violation_count_at_least")}
    if status == "ready":
        require(spec["bucket"] == "screened" and not report["blockers"]
                and report["seams"]["coverage"] == "complete"
                and verification["status"] == "ready" and checks["status"] == "pass"
                and checks["coverage"] == "complete_float" and checks["search_complete"]
                and checks["violation_count_at_least"] == 0, "incomplete acceptance evidence")
    if render:
        row["corrections"] = report["render"]["image_types_fixed"]
        row["render"], mapped = compare_render(before, Path(render).read_bytes(), bool(geometry))
        require(row["render"]["sha256"] == report["render_sha256"], "render digest mismatch")
    if geometry:
        row["geometry"] = compare_geometry(before, Path(geometry).read_bytes(), mapped)
        require(row["geometry"]["sha256"] == report["geometry_sha256"] == verification["sha256"],
                "geometry digest mismatch")
    return row, render


def renders(jobs, work, blender):
    """Render every emitted textured copy, including render-only review copies."""
    controls = []
    for j, (source, saved, row) in enumerate(jobs):
        controls.append([str(source), str(saved), str(work / f"view-{j:03}")])
    require(controls, "no render copies to check")
    batch = work / "render-inputs.json"
    batch.write_text(json.dumps(controls))
    log = work / "blender.log"
    with log.open("w") as stream:
        code = subprocess.run(
            [blender, "--background", "--factory-startup", "--disable-autoexec", "-t", "3",
             "--python-exit-code", "1", "--python", str(HERE / "render_glb.py"), "--", str(batch)],
            stdout=stream, stderr=subprocess.STDOUT, timeout=300, check=False,
        ).returncode
    text = log.read_text()
    require(code == 0 and "MESH_RENDER_BLENDER " in text, text[-1800:])
    for (_, _, row), (_, _, folder) in zip(jobs, controls):
        images = []
        for name in ("source.png", "saved.png"):
            with Image.open(Path(folder) / name) as image:
                require(image.mode == "RGBA" and image.size == (192, 192), "wrong render settings")
                images.append(np.array(image))
        first, second = images
        opaque = first[:, :, 3] == 255
        require(opaque.sum() > 100 and len(np.unique(first[opaque, :3], axis=0)) > 8, "empty or flat render")
        changed = int(np.any(first != second, axis=-1).sum())
        row["blender"] = dict(changed_pixels=changed, opaque_pixels=int(opaque.sum()),
                              source_rgba=digest(first.tobytes()), saved_rgba=digest(second.tobytes()))
    return text.split("MESH_RENDER_BLENDER ")[-1].splitlines()[0]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--originals", type=Path, required=True)
    parser.add_argument("--inventory", type=Path, default=HERE)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--blender", default="blender")
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--work", type=Path, help="Keep inspection files locally in this fresh directory")
    args = parser.parse_args()
    specs = inputs(args.inventory)
    source = args.originals.resolve()
    require(not args.output.exists() and args.workers > 0, "use a fresh output and positive worker count")
    if args.work:
        args.work.mkdir()
    with (nullcontext(args.work) if args.work else TemporaryDirectory()) as name:
        work = Path(name).resolve()
        with ProcessPoolExecutor(max_workers=args.workers) as pool:
            futures = {pool.submit(evaluate, spec, source, work): spec["id"] for spec in specs}
            results = []
            for f in as_completed(futures):
                try:
                    row, render = f.result()
                except Exception as exc:
                    print(f"ERROR {futures[f]:03} {exc}", flush=True)
                    continue
                print(f"{row['id']:03}", row["status"], row["blockers"], flush=True)
                results.append((row, render))
        require(len(results) == len(specs), "trial failed, see errors")
        results.sort(key=lambda item: item[0]["id"])
        jobs = [(source / f"{r['id']:03}.glb", saved, r) for r, saved in results if saved]
        version = renders(jobs, work, args.blender)
        rows = [r for r, _ in results]
        require([r["id"] for r in rows] == list(range(100)), "incomplete trial")
        for row in rows:
            path = source / f"{row['id']:03}.glb"
            require(digest(path.read_bytes()) == row["source_sha256"], "source drift after replay")
        summary = dict(status=Counter(r["status"] for r in rows), renders=len(jobs),
                       textures=sum(len(r["render"]["textures"]) for r in rows if r["render"]),
                       geometry=sum(r["geometry"] is not None for r in rows),
                       changed_pixels=sum(r["blender"]["changed_pixels"] for _, _, r in jobs))
        evidence = dict(protocol="geometry-copy-v1", revision=REV, numpy=np.__version__,
                        package=package_version("mesh-repair-mcp"),
                        pillow=PIL.__version__, blender=version, summary=summary, rows=rows)
        with args.output.open("x") as out:
            json.dump(evidence, out, indent=2, allow_nan=False)
            out.write("\n")
        print(summary)
        require(summary["changed_pixels"] == 0, "visual difference in rendered copies")


if __name__ == "__main__":
    main()
