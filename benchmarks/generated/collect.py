"""Audit the geometry of 100 pinned public GLBs. Only derived measurements are published."""
import argparse
import hashlib
import io
import json
import time
import struct
from pathlib import Path
from urllib.parse import quote
from urllib.request import urlopen

import numpy as np
import trimesh

REV = "7ccea51c54a516056d45e089d0436b39dd7d8dd0"
REPO = "3d-arena/3d-arena"
MODELS = ("Hunyuan3D-2.1", "TRELLIS.2-4B", "TripoSG")
ROOT = "https://huggingface.co"
MAX = 180 * 1024**2


def fetch(url, limit):
    for attempt in range(4):
        try:
            with urlopen(url, timeout=75) as r:
                data = r.read(limit + 1)
            if len(data) > limit:
                raise ValueError("File larger than declared size")
            return data
        except OSError:
            if attempt == 3:
                raise
            time.sleep(2 ** (attempt + 1))


def listing():
    groups = []
    for model in MODELS:
        url = f"{ROOT}/api/datasets/{REPO}/tree/{REV}/outputs/{model}?limit=1000"
        group = {}
        for f in json.loads(fetch(url, 2500000)):
            if not f["path"].endswith(".glb"):
                continue
            stem = Path(f["path"]).stem
            assert f["path"] == f"outputs/{model}/{stem}.glb"
            assert f["size"] <= MAX
            group[stem] = dict(model=model, prompt=stem, sha256=f["lfs"]["oid"], size=f["size"])
        print("inventory", model, len(group), flush=True)
        groups.append(group)
    common = set.intersection(*(set(d) for d in groups))
    def rank(s):
        return hashlib.sha256(("mesh-repair-v1/" + s).encode()).digest()
    names = sorted(common, key=rank)
    print("matched prompts", len(names), flush=True)
    assert len(names) >= 33
    rows = [g[n] for n in names[:33] for g in groups]
    rows.append(groups[0][sorted(set(groups[0]) - set(names[:33]), key=rank)[0]])
    assert len(rows) == 100 and len({row["sha256"] for row in rows}) == 100
    return [dict(id=i, **r) for i, r in enumerate(rows)]


def metrics(v, f):
    """Count indexed defects without filling boundaries or dropping duplicates."""
    if len(f) == 0 or len(v) == 0 or not np.isfinite(v).all() or f.min() < 0 or f.max() >= len(v):
        raise ValueError("empty or invalid geometry")
    # Encode triples in uint64 only when collision free.
    n = len(v)
    if n >= 2**21:
        raise ValueError("vertex count exceeds metric bound")
    x, y, z = np.sort(f, axis=1).T.astype(np.uint64)
    dup = len(f) - len(np.unique((x * n + y) * n + z))
    a, b, c = v[f[:, 0]], v[f[:, 1]], v[f[:, 2]]
    bad = np.all(np.cross(b - a, c - a) == 0, axis=1)
    i = f[~bad].reshape(-1).astype(np.int64)
    j = np.roll(f[~bad], -1, axis=1).reshape(-1).astype(np.int64)
    key = np.minimum(i, j) * n + np.maximum(i, j)
    _, order, count = np.unique(key, return_inverse=True, return_counts=True)
    forward = np.bincount(order.reshape(-1), weights=i < j)
    return dict(vertices=n, faces=len(f), duplicates=dup, degenerate=int(bad.sum()),
                boundary=int((count == 1).sum()), nonmanifold=int((count > 2).sum()),
                winding=int(((count == 2) & (forward != 1)).sum()))


def load(row, *, save_to=None):
    path = f"outputs/{row['model']}/{row['prompt']}.glb"
    raw = fetch(f"{ROOT}/datasets/{REPO}/resolve/{REV}/" + quote(path), row['size'])
    if len(raw) != row["size"] or hashlib.sha256(raw).hexdigest() != row["sha256"]:
        raise ValueError("source digest mismatch")
    if save_to is not None:
        with Path(save_to).open("xb") as out:
            out.write(raw)
    magic, version, size, length, tag = struct.unpack_from("<4sIII4s", raw)
    if (magic, version, size, tag) != (b"glTF", 2, len(raw), b"JSON"):
        raise ValueError("not GLB2")
    header = json.loads(raw[20:20 + length])
    if len(header["buffers"]) != 1 or "uri" in header["buffers"][0]:
        raise ValueError("standalone binary GLB required")
    # Ignore appearances in memory. Never resolve image URLs or external files.
    for key in ("images", "textures", "materials", "samplers"):
        header.pop(key, None)
    for mesh in header["meshes"]:
        for primitive in mesh["primitives"]:
            primitive.pop("material", None)
    h = json.dumps(header, separators=(",", ":")).encode()
    h += b" " * (-len(h) % 4)
    tail = raw[20+length:]
    if tail[4:8] != b"BIN\0":
        raise ValueError("no binary chunk")
    data = struct.pack("<4sIII4s", magic, version, 20+len(h)+len(tail), len(h), tag) + h + tail
    scene = trimesh.load_scene(io.BytesIO(data), file_type="glb", process=False, skip_materials=True)
    mesh = scene.to_geometry()
    if not isinstance(mesh, trimesh.Trimesh):
        raise ValueError("triangle scene required")
    has_uv = any("TEXCOORD_0" in p["attributes"] for m in header["meshes"] for p in m["primitives"])
    return np.array(mesh.vertices), np.array(mesh.faces), has_uv


def collect(row, folder):
    v, f, uv = load(row)
    indexed = metrics(v, f)
    # A diagnostic position view only. GLB UV seams can split vertex indices.
    positions, inv = np.unique(v, axis=0, return_inverse=True)
    joined = inv.reshape(-1)[f]
    welded = metrics(positions, joined)
    folder.mkdir(parents=True, exist_ok=True)
    np.savez(folder / f"{row['id']:03}.npz", v=positions, f=joined)
    return dict(**row, uv_declared=uv, indexed=indexed, positions=welded)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--shard", type=int, default=0)
    parser.add_argument("--total", type=int, default=1)
    parser.add_argument("--limit", type=int, default=100)
    args = parser.parse_args()
    assert 0 <= args.shard < args.total and 0 < args.limit <= 100
    args.out.mkdir(parents=True, exist_ok=False)
    rows = listing()
    failed = []
    for row in rows[:args.limit][args.shard::args.total]:
        try:
            data = collect(row, args.out)
            print("ARENA_ROW", json.dumps(data, separators=(",", ":")), flush=True)
            (args.out / f"{row['id']:03}.json").write_text(json.dumps(data) + "\n")
        except Exception as exc:
            print("FAILED", row["id"], type(exc).__name__, str(exc).split("?")[0][:160], flush=True)
            failed.append(row["id"])
    if failed:
        raise SystemExit(f"missing observations {failed}")
