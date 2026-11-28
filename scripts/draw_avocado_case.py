"""Render the two GLBs produced by examples/repair_asset_case.py.

Requires Pillow and matplotlib in addition to the installed project.
"""

import argparse
from io import BytesIO
import json
from pathlib import Path
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "examples"))
from repair_asset_case import Avocado


def render(asset):
    """Orthographic, backface-culled base-color view of the actual triangles."""
    material = asset.model["materials"][0]["pbrMetallicRoughness"]
    texture_id = asset.model["textures"][material["baseColorTexture"]["index"]][
        "source"
    ]
    view = asset.model["bufferViews"][asset.model["images"][texture_id]["bufferView"]]
    start = asset.binary_offset + view["byteOffset"]
    with Image.open(BytesIO(asset.data[start : start + view["byteLength"]])) as image:
        texture = np.array(image.convert("RGB"))
    uv = asset.attribute("TEXCOORD_0")
    # The cut face of the authored mesh points towards local -Z.
    eye = np.array([0.16, 0.04, -1.0])
    eye /= np.linalg.norm(eye)
    right = np.cross([0.0, 1.0, 0.0], eye)
    right /= np.linalg.norm(right)
    up = np.cross(eye, right)
    points = asset.vertices @ np.stack((right, -up, eye)).T
    width, height = 690, 420
    bounds = np.ptp(points[:, :2], axis=0)
    scale = min((width - 32) / bounds[0], (height - 12) / bounds[1])
    points[:, :2] -= (points[:, :2].max(axis=0) + points[:, :2].min(axis=0)) / 2
    points[:, :2] *= scale
    points[:, :2] += [width / 2, height / 2]
    pixels = np.full((height, width, 3), [247, 249, 247], dtype=np.uint8)
    depth = np.full((height, width), -np.inf)
    for face in asset.faces:
        a, b, c = points[face]
        denominator = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1])
        if denominator >= 0:
            continue
        left, top = np.floor(points[face, :2].min(axis=0)).astype(int)
        right_edge, bottom = np.ceil(points[face, :2].max(axis=0)).astype(int) + 1
        y, x = np.mgrid[top:bottom, left:right_edge] + 0.5
        s = ((b[1] - c[1]) * (x - c[0]) + (c[0] - b[0]) * (y - c[1])) / denominator
        t = ((c[1] - a[1]) * (x - c[0]) + (a[0] - c[0]) * (y - c[1])) / denominator
        w = 1 - s - t
        z = s * a[2] + t * b[2] + w * c[2]
        patch = depth[top:bottom, left:right_edge]
        visible = (s >= 0) & (t >= 0) & (w >= 0) & (z > patch)
        coord = np.stack((s[visible], t[visible], w[visible]), axis=-1) @ uv[face]
        tx, ty = ((coord % 1) * [texture.shape[1], texture.shape[0]]).astype(int).T
        pixels[top:bottom, left:right_edge][visible] = texture[ty, tx]
        patch[visible] = z[visible]
    return pixels


def draw(run_dir, output):
    report = json.loads((run_dir / "report.json").read_text(encoding="utf-8"))
    fig = plt.figure(figsize=(10, 3.85), dpi=155, facecolor="#f7f9f7")
    for label, offset in (("before", 0), ("after", 0.5)):
        ax = fig.add_axes([0.025 + offset, 0.23, 0.45, 0.60])
        ax.imshow(render(Avocado(run_dir / f"{label}.glb")))
        ax.set_axis_off()
        fig.text(
            0.025 + offset,
            0.89,
            label.title(),
            fontsize=17,
            fontweight="bold",
            color="#243b41",
        )
        conflicts = report[f"winding_conflicts_{label}"]
        fig.text(
            0.025 + offset,
            0.17,
            f"{conflicts} winding conflicts",
            fontsize=13,
            color="#243b41",
        )
    fig.text(
        0.025,
        0.044,
        "Base-color texture  ·  Back-facing triangles hidden",
        fontsize=10.5,
        color="#51666b",
    )
    fig.text(
        0.974, 0.044, "Matched view and scale", ha="right", fontsize=10, color="#51666b"
    )
    fig.savefig(output)
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_directory", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    draw(args.run_directory, args.output)
