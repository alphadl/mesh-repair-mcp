"""Render originals, repeat-original controls and candidates at six matched poses."""

import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
SIZE = 512


def render(batch):
    import bpy
    from mathutils import Vector

    sys.path.insert(0, str(HERE))
    from multiview import DIRECTIONS
    from render_glb import render as setup

    for source, candidate, destination in batch:
        root = Path(destination)
        root.mkdir()
        camera = None
        for label, asset in (("source", source), ("repeat", source), ("saved", candidate)):
            # The original 192px pose initializes the scene but does not enter the totals.
            camera = setup(Path(asset), root / f"{label}.png", camera)
            center, radius = camera
            scene = bpy.context.scene
            scene.render.resolution_x = scene.render.resolution_y = SIZE
            view = scene.camera
            for name, direction in DIRECTIONS.items():
                view.location = Vector(center) + Vector(direction).normalized() * (4 * radius)
                view.rotation_euler = (-Vector(direction)).to_track_quat("-Z", "Y").to_euler()
                scene.render.filepath = str(root / f"{label}{name}.png")
                bpy.ops.render.render(write_still=True)
    print("UNTANGLE_BLENDER", bpy.app.version_string)


def pixels(folder, name):
    import numpy as np
    from PIL import Image
    from geometry_trial import digest, require

    def read(label):
        with Image.open(folder / f"{label}{name}.png") as img:
            require(img.mode == "RGBA" and img.size == (SIZE, SIZE), "wrong render settings")
            array = np.asarray(img)
        opaque = array[:, :, 3] == 255
        require(opaque.sum() > 100 and np.ptp(array[opaque, :3]) > 8, "empty or flat view")
        return array

    source, repeat, saved = map(read, ("source", "repeat", "saved"))
    require(np.array_equal(source, repeat), "control render was not repeatable")
    a, b = source[:, :, 3], saved[:, :, 3]
    foreground = (a > 0) | (b > 0)
    # Transparent RGB can be arbitrary. Treat it as black on both sides.
    x = source[:, :, :3].astype(np.int16) * (a > 0)[:, :, None]
    y = saved[:, :, :3].astype(np.int16) * (b > 0)[:, :, None]
    delta = np.abs(x - y).max(axis=-1)
    return dict(source_rgba=digest(source.tobytes()), saved_rgba=digest(saved.tobytes()),
                foreground=int(foreground.sum()), rgba_changed=int(((delta > 0) | (a != b)).sum()),
                rgb_gt8=int((delta > 8).sum()), alpha_changed=int((a != b).sum()),
                silhouette_128=int(((a >= 128) ^ (b >= 128)).sum()))


def compare(blender, jobs, work):
    from geometry_trial import digest, require
    from multiview import DIRECTIONS

    batch = work / "batch.json"
    items = [[str(source), str(saved), str(work / f"views-{row['id']:03}")]
             for source, saved, row in jobs]
    batch.write_text(json.dumps(items))
    log = work / "blender.log"
    with log.open("w") as stream:
        result = subprocess.run(
            [blender, "-b", "--factory-startup", "--disable-autoexec", "-t", "4", "--python-exit-code",
             "1", "--python", str(Path(__file__).resolve()), "--", str(batch)],
            stdout=stream, stderr=subprocess.STDOUT, timeout=1800,
        )
    output = log.read_text(errors="replace")
    require(result.returncode == 0 and "UNTANGLE_BLENDER " in output, output[-2000:])
    for (source, saved, row), (_, _, dest) in zip(jobs, items):
        require(digest(source.read_bytes()) == row["source_sha256"]
                and digest(saved.read_bytes()) == row["render_sha256"], "asset changed during rendering")
        row["views"] = {name: pixels(Path(dest), name) for name in DIRECTIONS}
    return dict(version=output.split("UNTANGLE_BLENDER ")[-1].splitlines()[0],
                resolution=[SIZE, SIZE], directions=DIRECTIONS, samples=4,
                exact_repeat_controls=len(jobs) * len(DIRECTIONS))


if __name__ == "__main__":
    render(json.loads(Path(sys.argv[sys.argv.index("--") + 1]).read_text()))
