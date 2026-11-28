"""Draw the README comparisons from an examples/repair_gallery.py output directory.

Install NumPy and Matplotlib, then run python scripts/draw_repair_gallery.py RUN_DIR.
Each pair uses a shared orthographic projection, bounding box and color scale.
"""

import argparse
from collections import Counter
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
from matplotlib import pyplot as plt
from matplotlib.patches import Rectangle
import numpy as np


PAPER = "#f7f9f7"
INK = "#243b41"
MUTED = "#51666b"
SURFACE = "#afc6cb"
DEFECT = "#ea9860"
REPAIR = "#5fafa0"
DEEP = "#b75a29"
CAMERA = {
    "missing-collar": (3.2, -5.5, 1.02),
    "detached-fragments": (3, -6, 6.2),
    "dented-panel": (2.9, -5.8, 2.9),
}


def rgb(color):
    return np.array([int(color[i : i + 2], 16) for i in (1, 3, 5)], dtype=float)


def read_mesh(path):
    with np.load(path, allow_pickle=False) as data:
        return data["vertices"].astype(float), data["faces"].astype(int)


def unit(vector):
    return vector / np.linalg.norm(vector)


def edge_multiplicities(faces):
    return Counter(
        tuple(sorted((a, b))) for face in faces for a, b in zip(face, np.roll(face, -1))
    )


def face_keys(mesh):
    # The example checks that retained geometry is identical after reopening.
    # Coordinate keys also match retained triangles if their indices changed.
    vertices, faces = mesh
    return [tuple(sorted(map(tuple, vertices[face]))) for face in faces]


def appearance(case_id, pair, measured):
    colors = [np.tile(rgb(SURFACE), (len(faces), 1)) for _, faces in pair]
    outlines = [set(), set()]
    if case_id == "missing-collar":
        initial = set(face_keys(pair[0]))
        for i, (_, faces) in enumerate(pair):
            outlines[i] = {
                edge for edge, count in edge_multiplicities(faces).items() if count == 1
            }
        added = [key not in initial for key in face_keys(pair[1])]
        colors[1][added] = rgb(REPAIR)
        metrics = [f"{len(edges)} open boundary edges" for edges in outlines]
        legend = [(DEEP, "Open boundary"), (REPAIR, "New bridge triangles")]
    elif case_id == "detached-fragments":
        retained = set(face_keys(pair[1]))
        removed = [key not in retained for key in face_keys(pair[0])]
        colors[0][removed] = rgb(DEFECT)
        counts = [measured[state]["num_components"] for state in ("before", "after")]
        metrics = [
            f"{count} connected component{'s' if count != 1 else ''}"
            for count in counts
        ]
        legend = [(DEFECT, "Detached fragments"), (SURFACE, "Main body")]
    else:
        depth = max(-float(vertices[:, 2].min()) for vertices, _ in pair)
        if depth <= 0:
            raise ValueError("The dented panel needs geometry below the z=0 reference.")
        metrics = []
        for i, (vertices, faces) in enumerate(pair):
            heights = vertices[:, 2]
            fraction = np.clip(-heights[faces].mean(axis=1) / depth, 0, 1)
            colors[i] += fraction[:, None] * (rgb(DEEP) - rgb(SURFACE))
            metrics.append(
                f"Deepest vertex  {max(0, -float(heights.min())):.3g} units below plane"
            )
        legend = [(SURFACE, "At reference plane"), (DEEP, "Below plane (face mean)")]
    return colors, outlines, metrics, legend


def project_pair(pair, direction, width, height):
    toward_eye = unit(np.array(direction))
    horizontal = unit(np.cross([0, 0, 1], toward_eye))
    up = np.cross(toward_eye, horizontal)
    basis = np.stack([horizontal, -up, toward_eye], axis=1)
    projected = [vertices @ basis for vertices, _ in pair]
    all_uv = np.concatenate([p[:, :2] for p in projected])
    lower, upper = all_uv.min(axis=0), all_uv.max(axis=0)
    scale = 0.93 * min(np.array([width, height]) / np.maximum(upper - lower, 1e-12))
    for points in projected:
        points[:, :2] = (points[:, :2] - (upper + lower) / 2) * scale + np.array(
            [width, height]
        ) / 2
    return projected, toward_eye


def rasterize(vertices, faces, projected, face_colors, boundary, view, width, height):
    """Depth-test triangle interiors and their edges at identical sample positions."""
    image = np.tile(rgb(PAPER).astype(np.uint8), (height, width, 1))
    zbuffer = np.full((height, width), -np.inf)
    light = unit(np.array([-0.2, -0.55, 1.0]))
    for face, color in zip(faces, face_colors):
        a, b, c = projected[face]
        area = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
        if abs(area) < 1e-8:
            continue
        xy = projected[face, :2]
        left, top = np.maximum(0, np.floor(xy.min(axis=0)).astype(int))
        right, bottom = np.minimum(
            [width, height], np.ceil(xy.max(axis=0)).astype(int) + 1
        )
        y, x = np.ogrid[top:bottom, left:right]
        x, y = x + 0.5, y + 0.5
        alpha = ((b[0] - x) * (c[1] - y) - (b[1] - y) * (c[0] - x)) / area
        beta = ((c[0] - x) * (a[1] - y) - (c[1] - y) * (a[0] - x)) / area
        gamma = 1 - alpha - beta
        depth = alpha * a[2] + beta * b[2] + gamma * c[2]
        part = zbuffer[top:bottom, left:right]
        visible = (
            (alpha >= -1e-9) & (beta >= -1e-9) & (gamma >= -1e-9) & (depth >= part)
        )
        if not visible.any():
            continue
        q, r, s = vertices[face]
        normal = unit(np.cross(r - q, s - q))
        if normal @ view < 0:
            normal = -normal
        shade = 0.74 + 0.31 * max(0, normal @ light)
        region = image[top:bottom, left:right]
        region[visible] = np.clip(color * shade, 0, 255).astype(np.uint8)
        # A barycentric weight times its triangle's altitude is the Euclidean
        # distance, in pixels, to the opposite edge.
        for i, weight in enumerate((alpha, beta, gamma)):
            j, k = (i + 1) % 3, (i + 2) % 3
            edge = tuple(sorted((face[j], face[k])))
            distance = weight * abs(area) / np.linalg.norm(xy[j] - xy[k])
            if edge in boundary:
                region[visible & (distance < 5)] = rgb(DEEP)
            else:
                region[visible & (distance < 0.9)] = np.clip(
                    color * (0.63 * shade), 0, 255
                )
        part[visible] = depth[visible]
    return image


def draw(case_id, run_dir, output_dir, measured):
    pair = [
        read_mesh(run_dir / case_id / f"{state}.npz") for state in ("before", "after")
    ]
    colors, outlines, metrics, legend = appearance(case_id, pair, measured)
    width, height = 850, 430
    projected, view = project_pair(pair, CAMERA[case_id], width, height)
    fig = plt.figure(figsize=(10, 3.85), dpi=155, facecolor=PAPER)
    for i, (vertices, faces) in enumerate(pair):
        left = 0.025 + i * 0.5
        fig.text(
            left, 0.89, ("Before", "After")[i], fontsize=17, weight="bold", color=INK
        )
        ax = fig.add_axes((left, 0.235, 0.45, 0.62))
        image = rasterize(
            vertices, faces, projected[i], colors[i], outlines[i], view, width, height
        )
        ax.imshow(image, interpolation="lanczos")
        ax.set_axis_off()
        fig.text(left, 0.17, metrics[i], fontsize=13, color=INK)
    fig.add_artist(
        Rectangle(
            (0.5, 0.15),
            0.001,
            0.78,
            transform=fig.transFigure,
            color="#cbd7d6",
            linewidth=0,
        )
    )
    fig.add_artist(
        Rectangle(
            (0.025, 0.118),
            0.95,
            0.002,
            transform=fig.transFigure,
            color="#cbd7d6",
            linewidth=0,
        )
    )
    for x, (color, text) in zip((0.025, 0.335), legend):
        fig.add_artist(
            Rectangle(
                (x, 0.044),
                0.012,
                0.031,
                transform=fig.transFigure,
                color=color,
                linewidth=0,
            )
        )
        fig.text(x + 0.02, 0.044, text, fontsize=10.5, color=MUTED)
    fig.text(
        0.974, 0.044, "Matched view and scale", ha="right", fontsize=10, color=MUTED
    )
    fig.savefig(output_dir / f"{case_id}.png", facecolor=PAPER)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path)
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path(__file__).resolve().parents[1]
        / "docs"
        / "images"
        / "repair-gallery",
    )
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    manifest = json.loads((args.run_dir / "manifest.json").read_text(encoding="utf-8"))
    for case in manifest["cases"]:
        draw(case["id"], args.run_dir, args.output_dir, case)


if __name__ == "__main__":
    main()
