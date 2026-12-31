"""Supplementary views on the 38 textured GLB pairs in a retained 0.13 replay.

Run with plain Python as documented in README.md. Blender runs only the rendering
stage. Each pair uses the same world-space bounding box, lighting and camera.
"""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory


HERE = Path(__file__).resolve().parent
# A fixed orthogonal frame, rotated away from edge-on views of thin sheets.
DIRECTIONS = {
    "+A": (1, -2, 2), "-A": (-1, 2, -2),
    "+B": (2, 2, 1), "-B": (-2, -2, -1),
    "+C": (-2, 1, 2), "-C": (2, -1, -2),
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def render_views(jobs):
    import bpy
    from mathutils import Vector

    spec = importlib.util.spec_from_file_location("render_glb", HERE / "render_glb.py")
    renderer = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(renderer)
    for source, copy, root in jobs:
        folder = Path(root)
        folder.mkdir()
        pose = None
        for name, asset in (("source", source), ("copy", copy)):
            # Reproduce the published camera first, then reuse its scene.
            pose = renderer.render(Path(asset), folder / (name + ".png"), pose)
            center, radius = pose
            scene = bpy.context.scene
            scene.render.resolution_x = scene.render.resolution_y = 384
            cam = scene.camera
            for i, direction in enumerate(DIRECTIONS.values()):
                cam.location = Vector(center) + Vector(direction).normalized() * (4 * radius)
                cam.rotation_euler = (-Vector(direction)).to_track_quat("-Z", "Y").to_euler()
                scene.render.filepath = str(folder / f"{name}-{i}.png")
                bpy.ops.render.render(write_still=True)
    print("MULTIVIEW_BLENDER", bpy.app.version_string)


def verify(folder, suffix, size):
    import numpy as np
    from PIL import Image

    arrays = []
    for name in ("source", "copy"):
        with Image.open(folder / f"{name}{suffix}.png") as image:
            if image.size != (size, size) or image.mode != "RGBA":
                raise ValueError("Unexpected image format")
            arrays.append(np.asarray(image))
    original, saved = arrays
    opaque = original[:, :, 3] == 255
    if opaque.sum() <= 100 or len(np.unique(original[opaque, :3], axis=0)) <= 8:
        raise ValueError(f"Empty or flat render at {folder.name}{suffix}")
    return dict(source_rgba=digest(original.tobytes()), copy_rgba=digest(saved.tobytes()),
                opaque_pixels=int(opaque.sum()), changed_pixels=int(np.any(original != saved, axis=2).sum()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--originals", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--blender", default="blender")
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(args.output)
    ledger = (HERE / "geometry-0.13.0.json").read_text(encoding="utf-8").encode("utf-8")
    rows = [r for r in json.loads(ledger)["rows"] if r["render"]]
    if len(rows) != 38:
        raise ValueError("Incomplete render inventory")
    with TemporaryDirectory() as temp:
        root = Path(temp)
        jobs = []
        for row in rows:
            key = f"{row['id']:03}"
            original = args.originals.resolve() / (key + ".glb")
            copy = args.work.resolve() / key / "render.glb"
            if (digest(original.read_bytes()) != row["source_sha256"]
                    or digest(copy.read_bytes()) != row["render"]["sha256"]):
                raise ValueError("Mismatched input " + key)
            jobs.append([str(original), str(copy), str(root / key)])
        batch = root / "inputs.json"
        batch.write_text(json.dumps(jobs))
        log = root / "render.log"
        with log.open("w") as stream:
            result = subprocess.run([
                args.blender, "-b", "--factory-startup", "--disable-autoexec", "-t", "4",
                "--python-exit-code", "1", "--python", str(Path(__file__).resolve()),
                "--", "--render-views", str(batch),
            ], stdout=stream, stderr=subprocess.STDOUT, timeout=1800, check=False)
        text = log.read_text(errors="replace")
        if result.returncode or "MULTIVIEW_BLENDER " not in text:
            raise RuntimeError(text[-1600:])
        version = text.split("MULTIVIEW_BLENDER ")[-1].splitlines()[0]
        records = []
        for row, (_, _, folder) in zip(rows, jobs):
            check = verify(Path(folder), "", 192)
            if check["changed_pixels"]:
                raise ValueError(f"Original camera mismatch at {row['id']}")
            views = {key: verify(Path(folder), f"-{i}", 384)
                     for i, key in enumerate(DIRECTIONS)}
            records.append(dict(id=row["id"], baseline_matches_ledger=(
                check["source_rgba"] == row["blender"]["source_rgba"]), views=views))
    total = sum(view["changed_pixels"] for r in records for view in r["views"].values())
    data = dict(protocol="oblique-views-v1", directions=DIRECTIONS, ledger_sha256=digest(ledger), blender=version,
                resolution=[384, 384], pairs=len(rows), comparisons=len(rows) * 6,
                changed_pixels=total, rows=records)
    with args.output.open("x") as out:
        json.dump(data, out, indent=2)
        out.write("\n")
    print({key: value for key, value in data.items() if key != "rows"})
    if total:
        raise ValueError("Pixel mismatch in oblique views")


if __name__ == "__main__":
    if sys.argv[-3:-1] == ["--", "--render-views"]:
        render_views(json.loads(Path(sys.argv[-1]).read_text()))
    else:
        main()
