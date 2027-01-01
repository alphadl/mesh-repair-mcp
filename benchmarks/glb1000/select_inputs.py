"""Select matched GLBs before measurement. The manifest contains no model bytes."""
import argparse
import hashlib
import json
import subprocess
import tempfile
from pathlib import Path

REV = "7ccea51c54a516056d45e089d0436b39dd7d8dd0"
REPO = "3d-arena/3d-arena"
HERE = Path(__file__).resolve().parent
MODELS = (
    "Hunyuan3D-2.1", "TRELLIS.2-4B", "TripoSG", "Hunyuan3D-2", "TRELLIS", "TripoSR",
    "SF3D", "SPAR3D", "InstantMesh", "3DTopia-XL", "BLIP-3D", "Hi3D-1.0",
    "Hi3DGen", "MeshFormer", "Meshy-6", "Real3D", "Strawb3rry", "UniLat3D-Mesh",
    "Unique3D", "Zaohaowu3D",
)


def inventory(model, cache):
    dest = cache / (model + ".json")
    if not dest.exists():
        url = f"https://huggingface.co/api/datasets/{REPO}/tree/{REV}/outputs/{model}?limit=1000"
        subprocess.run(["curl", "-fsSL", "--retry", "4", "--max-time", "120", url, "-o", str(dest)], check=True)
    group = {}
    for item in json.loads(dest.read_bytes()):
        if not item["path"].endswith(".glb"):
            continue
        stem = Path(item["path"]).stem
        if item["path"] != f"outputs/{model}/{stem}.glb" or stem in group:
            raise ValueError(item["path"])
        group[stem] = dict(model=model, prompt=stem, sha256=item["lfs"]["oid"], size=item["size"])
    return group


def select(cache):
    old = json.loads((HERE.parent / "generated/results.json").read_bytes())["native"]
    groups = [inventory(m, cache) for m in MODELS]
    common = set.intersection(*(set(g) for g in groups))
    common -= {r["prompt"] for r in old}
    names = sorted(common, key=lambda s: hashlib.sha256(("glb1000-v1/" + s).encode()).digest())[:50]
    rows = [g[n] for n in names for g in groups]
    if (len(rows) != 1000 or len({r["sha256"] for r in rows + old}) != 1100
            or max(r["size"] for r in rows) > 180 * 1024**2):
        raise ValueError("inventory changed or duplicate model")
    metadata = cache / "metadata.jsonl"
    if not metadata.exists():
        url = f"https://huggingface.co/datasets/{REPO}/resolve/{REV}/outputs/metadata.jsonl"
        subprocess.run(["curl", "-fsSL", "--retry", "4", "--max-time", "120", url, "-o", str(metadata)], check=True)
    if hashlib.sha256(metadata.read_bytes()).hexdigest() != "0d8cac9d91c4fb51542b11e7dff9a1f0c570f73888ba6577753f0249f39033b4":
        raise ValueError("3D Arena metadata drift")
    index = {(r["model"], r["input"], r["file_name"])
             for r in map(json.loads, metadata.read_bytes().splitlines())}
    for r in rows:
        name = f"{r['model']}/{r['prompt']}.glb"
        if (r["model"], r["prompt"], name) not in index:
            raise ValueError(f"metadata mismatch: {name}")
    return dict(repo=REPO, revision=REV, rows=[dict(id=i, **r) for i, r in enumerate(rows)])


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--inventory", type=Path)
    args = p.parse_args()
    with tempfile.TemporaryDirectory() as work:
        print(json.dumps(select(args.inventory or Path(work)), indent=2))
