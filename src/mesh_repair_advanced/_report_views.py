"""Bounded, orthographic previews of the actual indexed triangles, with no GUI."""

import base64
from collections import Counter
import struct
import zlib

import numpy as np

# Bound both retained geometry and the rasterizer's worst-case work. A point
# preview avoids inventing holes by discarding triangles on very large meshes.
_WIDTH, _HEIGHT = 768, 472
_MAX_FACES = 8000
_MAX_SAMPLE_FACES = 32000
_MAX_AREA = 12_000_000
_ORANGE = (208, 69, 22)


def _png(pixels):
    def chunk(tag, data):
        return (
            struct.pack(">I", len(data))
            + tag
            + data
            + struct.pack(">I", zlib.crc32(tag + data))
        )

    header = struct.pack(">IIBBBBB", _WIDTH, _HEIGHT, 8, 2, 0, 0, 0)
    rows = b"".join(b"\x00" + row.tobytes() for row in pixels)
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
    png += chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")
    return "data:image/png;base64," + base64.b64encode(png).decode("ascii")


def _marks(faces):
    """Flag duplicate faces and open, non-manifold or inconsistently wound edges."""
    triangles = [tuple(sorted(face)) for face in faces]
    counts = Counter(triangles)
    directed = [
        [(b, c), (c, a), (a, b)]  # opposite each barycentric coordinate
        for a, b, c in faces.tolist()
    ]
    edges = Counter(edge for row in directed for edge in row)
    return [
        (counts[key] > 1, [edges[a, b] != 1 or edges[b, a] != 1 for a, b in row])
        for key, row in zip(triangles, directed)
    ]


def _raster(tris, marks, tint):
    pixels = np.full((_HEIGHT, _WIDTH, 3), (243, 247, 248), dtype=np.uint8)
    low = np.floor(tris[:, :, :2].min(axis=1)).astype(int)
    high = np.ceil(tris[:, :, :2].max(axis=1)).astype(int)
    pixel_budget = np.prod(high - low + 1, axis=1).sum()
    normals = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
    # A sheet seen exactly edge-on would otherwise produce a blank image.
    edge_on = not np.any(np.abs(normals[:, 2]) >= 1e-8)
    if marks is None or pixel_budget > _MAX_AREA or edge_on:
        # Project vertices as points, with no diagnostic colors inferred from a sample.
        xy = tris[:, :, :2].reshape(-1, 2).astype(int)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                pixels[xy[:, 1] + dy, xy[:, 0] + dx] = tint
        return _png(pixels), True

    depth = np.full((_HEIGHT, _WIDTH), -np.inf)
    for i, (a, b, c) in enumerate(tris):
        nx, ny, nz = normals[i]
        if abs(nz) < 1e-8:
            continue
        left, top = low[i]
        right, bottom = high[i] + 1
        region = np.s_[top:bottom, left:right]
        y, x = np.ogrid[top:bottom, left:right]
        x, y = x - a[0], y - a[1]
        u = ((c[1] - a[1]) * x - (c[0] - a[0]) * y) / nz
        v = ((b[0] - a[0]) * y - (b[1] - a[1]) * x) / nz
        w = 1 - u - v
        z = a[2] + (b[2] - a[2]) * u + (c[2] - a[2]) * v
        visible = (w >= -1e-8) & (u >= -1e-8) & (v >= -1e-8) & (z > depth[region])
        if not visible.any():
            continue
        depth[region][visible] = z[visible]
        duplicate, flagged = marks[i]
        # Screen Y points down, so a positive projected normal is a back face.
        base = (237, 150, 83) if duplicate or nz > 0 else tint
        light = (
            np.sign(nz)
            * (-0.32 * nx - 0.72 * ny + 0.58 * nz)
            / np.linalg.norm(normals[i])
        )
        color = np.clip(np.multiply(base, 0.64 + 0.54 * max(0, light)), 0, 255)
        pixels[region][visible] = color
        for weight, start, end, flag in zip((w, u, v), (b, c, a), (c, a, b), flagged):
            width = (3.4 if flag else 0.42) * np.hypot(*(start[:2] - end[:2])) / abs(nz)
            pixels[region][visible & (weight < width)] = (
                _ORANGE if flag else color * 0.74
            )
    return _png(pixels), False


def projections(before, after):
    """Return matching angled and top views plus a flag for each point preview."""
    meshes = [before] if after is None else [before, after]
    coordinates = []
    overlays = []
    for mesh in meshes:
        faces = mesh.faces
        if len(faces) > _MAX_FACES:
            indices = np.linspace(
                0, len(faces) - 1, min(len(faces), _MAX_SAMPLE_FACES), dtype=int
            )
            faces = faces[indices]
            overlays.append(None)
        else:
            overlays.append(_marks(faces))
        coordinates.append(mesh.vertices[faces])

    # Normalize before projecting. Subtracting two large finite coordinates
    # directly could otherwise overflow even for valid imported positions.
    largest = max(np.abs(points).max() for points in coordinates) or 1.0
    geometry = [points / largest for points in coordinates]
    origin = geometry[0][0, 0]
    frames = []
    for direction in ((1, -1.6, 1.45), (0, 0, 1)):
        eye = np.array(direction, dtype=float)
        eye /= np.linalg.norm(eye)
        right = (
            np.array([-eye[1], eye[0], 0.0]) if eye[0] else np.array([1.0, 0.0, 0.0])
        )
        right /= np.linalg.norm(right)
        transform = np.column_stack((right, np.cross(right, eye), eye))
        positions = [(points - origin) @ transform for points in geometry]
        combined = np.concatenate(positions).reshape(-1, 3)
        center = (combined.min(axis=0) + combined.max(axis=0)) / 2
        span = np.maximum(np.ptp(combined[:, :2], axis=0), 1e-16)
        scale = min((_WIDTH - 76) / span[0], (_HEIGHT - 60) / span[1])
        colors = [(141, 175, 191), (94, 175, 164)]
        frames.append(
            [
                _raster(
                    (position - center) * scale + (_WIDTH / 2, _HEIGHT / 2, 0),
                    marks,
                    color,
                )
                for position, marks, color in zip(positions, overlays, colors)
            ]
        )
    return frames
