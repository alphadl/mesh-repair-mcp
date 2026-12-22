"""Compare two scoring rules on four fixed SolidCraft exports. See SCX.md."""

import argparse
from hashlib import sha256
from io import BytesIO
import json
import math
from pathlib import Path
import struct
from zipfile import ZipFile

# Only these four known single-body fixtures support the measurement shortcut below.
REPLAY_SHA256 = "6d3ec79bc0b1a9393ae32a16619a18d9f15844722cedb95171299bab02c9f61a"
TASK = Path(__file__).with_suffix(".json")


def body_ok(volume, bbox, ref):
    return (
        abs(volume - ref["volume"]) <= 0.001 * ref["volume"]
        and all(
            abs(x - y) <= 0.05
            for corner, expected in zip(bbox, ref["bbox"], strict=True)
            for x, y in zip(corner, expected, strict=True)
        )
    )


def signed_volume(a, b, c):
    """Oriented volume of the tetrahedron formed with the origin."""
    return (
        a[0] * (b[1] * c[2] - b[2] * c[1])
        + a[1] * (b[2] * c[0] - b[0] * c[2])
        + a[2] * (b[0] * c[1] - b[1] * c[0])
    ) / 6


def measure(stl):
    faces = [(t[3:6], t[6:9], t[9:12]) for t in struct.iter_unpack("<12fH", stl[84:])]
    volume = math.fsum(signed_volume(*face) for face in faces)
    axes = tuple(zip(*(v for face in faces for v in face)))
    bbox = [[f(axis) for axis in axes] for f in (min, max)]

    # Exclude cap triangles before looking for hole walls. Default tessellation
    # adds interior vertices to the caps. The four outside walls are at X/Y limits.
    rim = {
        (x, y)
        for a, b, c in faces if not a[2] == b[2] == c[2]
        for x, y, _ in (a, b, c) if abs(x) < 30 and abs(y) < 20
    }
    holes = []
    for sign in (-1, 1):
        ring = [(x, y) for x, y in rim if sign * x > 0]
        if len(ring) != 40:
            raise ValueError("Expected 40 projected vertices per opening")
        center = tuple((min(v) + max(v)) / 2 for v in zip(*ring))
        diameter = 2 * max(math.dist(center, p) for p in ring)
        holes.append((center, diameter))
    return volume, bbox, holes


def check_holes(holes, drawing):
    individual = all(
        math.dist(center, h["center"]) <= h["tolerance"]
        and abs(diameter - h["diameter"]) <= h["tolerance"]
        for (center, diameter), h in zip(holes, drawing["expected_holes"], strict=True)
    )
    pitch = math.dist(holes[0][0], holes[1][0])
    spec = drawing["expected_hole_spacing"]
    return individual, pitch, abs(pitch - spec["distance"]) <= spec["tolerance"]


def run(archive):
    data = archive.read_bytes()
    if sha256(data).hexdigest() != REPLAY_SHA256:
        raise ValueError("Expected the pinned plate-replay.zip linked in SCX.md")
    (ref,) = json.loads(TASK.read_text(encoding="utf-8"))["two_hole_pitch"]["bodies"]
    print("STL                    volume_mm3    body   holes  pitch_mm  spacing")
    with ZipFile(BytesIO(data)) as z:
        drawing = json.loads(z.read("plate.json"))
        for prefix in ("", "compact/"):
            for name in ("nominal", "offset"):
                path = prefix + name + ".stl"
                volume, bbox, holes = measure(z.read(path))
                body = body_ok(volume, bbox, ref)
                single, pitch, spacing = check_holes(holes, drawing)
                print(
                    f"{path:22} {volume:12.6f}  {str(body):5}  {str(single):5}  "
                    f"{pitch:8.5f}  {spacing}"
                )
                report = json.loads(z.read(prefix + name + ".json"))
                target = 40.00 if name == "nominal" else 40.08
                if not (
                    body and single and spacing == (name == "nominal")
                    and abs(pitch - target) < 1e-5
                    and abs(pitch - report["checks"]["holes"]["measured_spacing"]) < 1e-5
                    and report["status"] == ("ready" if spacing else "failed")
                ):
                    raise ValueError(f"Unexpected control result for {path}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    run(parser.parse_args().archive)
