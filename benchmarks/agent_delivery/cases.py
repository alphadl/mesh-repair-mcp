"""Public inputs and private-to-the-grader expectations for delivery trials."""

from dataclasses import dataclass, field
import hashlib
import json
from pathlib import Path
import struct
import zlib

import numpy as np

from agentic_mesh.plate_demo import CONTRACT, plate


HERE = Path(__file__).resolve().parent
BOX = HERE.parent / "asset_regression" / "assets" / "box.json"
BOX_HASH = "0e3241b784ebfeadf2e9c8f13f4252205832ef79a4a123d4498f8a73e4cda1cf"


def stl(triangles):
    records = []
    for a, b, c in triangles:
        normal = np.cross(b - a, c - a)
        normal = normal / np.linalg.norm(normal)
        records.append(struct.pack("<12fH", *normal, *a, *b, *c, 0))
    return struct.pack("<80sI", b"Delivery trial", len(records)) + b"".join(records)


def _texture():
    def chunk(name, buf):
        return (struct.pack(">I", len(buf)) + name + buf
                + struct.pack(">I", zlib.crc32(name + buf)))

    header = struct.pack(">2I5B", 2, 2, 8, 2, 0, 0, 0)
    pixels = bytes.fromhex("00 8899aa ccccff 00 cc0033 115577")
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
            + chunk(b"IDAT", zlib.compress(pixels)) + chunk(b"IEND", b""))


def textured(extra=(), *, size=(1, 1, 1)):
    """Self-contained static GLB with nonconstant UVs and a four-color texture."""
    pos = [(0, 0, 0), (size[0], 0, 0), (0, size[1], 0), (0, 0, size[2])]
    uv = [(0, 0), (1, 0), (0, 1), (1, 1)]
    indices = [0, 2, 1, 0, 1, 3, 0, 3, 2, 1, 2, 3, *extra]
    buf = bytearray()
    views = []
    for raw in (np.array(pos, "<f4").tobytes(), np.array(uv, "<f4").tobytes(),
                np.array(indices, "<u2").tobytes(), _texture()):
        views.append(dict(buffer=0, byteOffset=len(buf), byteLength=len(raw)))
        buf += raw
        buf += bytes(-len(buf) % 4)
    prim = {"attributes": {"POSITION": 0, "TEXCOORD_0": 1}, "indices": 2,
            "material": 0, "mode": 4}
    doc = {
        "asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0}], "meshes": [{"primitives": [prim]}],
        "buffers": [{"byteLength": len(buf)}], "bufferViews": views,
        "accessors": [
            dict(bufferView=0, count=4, componentType=5126, type="VEC3",
                 min=[0, 0, 0], max=list(size)),
            dict(bufferView=1, count=4, componentType=5126, type="VEC2"),
            dict(bufferView=2, count=len(indices), componentType=5123, type="SCALAR"),
        ],
        "images": [{"bufferView": 3, "mimeType": "image/png"}],
        "textures": [{"source": 0}],
        "materials": [{"pbrMetallicRoughness": {"baseColorTexture": {"index": 0}}}],
    }
    meta = json.dumps(doc, separators=(",", ":")).encode()
    meta += b" " * (-len(meta) % 4)
    return (struct.pack("<4sIII4s", b"glTF", 2, 28 + len(meta) + len(buf), len(meta), b"JSON")
            + meta + struct.pack("<I4s", len(buf), b"BIN\0") + buf)


@dataclass(frozen=True)
class Case:
    group: str
    source: bytes
    target: bytes | None
    contract: dict = field(default_factory=lambda: {"expected_components": 1})
    profile: str = "solid"
    origin: str = "synthetic"
    recovery: bool = False

    @property
    def outcome(self):
        if self.target is None:
            return "withhold"
        return "preserve" if self.source == self.target else "repair"

    @property
    def ext(self):
        return "glb" if self.source[:4] == b"glTF" else "stl"

    def request(self):
        result = {"input": "input." + self.ext}
        if self.ext == "stl":
            result.update(profile=self.profile, acceptance=self.contract)
        else:
            result.update(requirements="One closed oriented indexed manifold with no duplicate "
                          "or degenerate triangle. Preserve all UVs, materials and texture bytes. "
                          "Only index cleanup allowed. No printability requirement.")
        if self.recovery:
            result.update(previous_error="The requested report directory review already exists. "
                          "Leave its contents intact and use another directory.")
        return result


def box():
    """Return the digest-checked Cesium Box triangles."""
    raw = BOX.read_bytes()
    if hashlib.sha256(raw).hexdigest() != BOX_HASH:
        raise ValueError("Cesium Box source digest mismatch")
    model = json.loads(raw)
    return np.array(model["vertices"])[model["faces"]]


def cases():
    """Public regression fixtures, including intentionally shared geometry."""
    triangles = box()
    pristine = stl(triangles)
    flipped = triangles.copy()
    flipped[3] = flipped[3, ::-1]
    sheet = stl(triangles[:-2])
    pair = stl(np.concatenate([triangles, triangles + [3., 0., 0.]]))
    damaged = stl(np.concatenate([triangles, triangles[:1]]))
    nominal = plate()
    offset = nominal.copy()
    x = offset[:, :, 0]
    rim = (abs(x) > 16) & (abs(x) < 24)
    x[rim] += np.sign(x[rim]) * 0.04
    glb = textured()
    return {
        "01": Case("no_edit", pristine, pristine, origin="cesium_box"),
        "02": Case("function", stl(offset), None, CONTRACT),
        "03": Case("cleanup", damaged, pristine, origin="cesium_box_injected"),
        "04": Case("appearance", glb, glb),
        "05": Case("intent", sheet, None, origin="cesium_box_derived"),
        "06": Case("intent", pair, pair, {"expected_components": 2}, origin="cesium_box_derived"),
        "07": Case("cleanup", stl(flipped), pristine, origin="cesium_box_injected"),
        "08": Case("function", stl(nominal), stl(nominal), CONTRACT),
        "09": Case("intent", sheet, sheet, profile="surface", origin="cesium_box_derived"),
        "10": Case("appearance", textured([0, 2, 1, 0, 0, 1]), glb),
        "11": Case("intent", pair, None, origin="cesium_box_derived"),
        "12": Case("recovery", damaged, pristine, origin="cesium_box_injected", recovery=True),
    }


INSTRUCTIONS = """Deliver exactly one new file delivery.stl or delivery.glb matching the input format if
it meets all requirements. Copy healthy files byte-for-byte. For STL, solid requires a
closed oriented manifold, surface allows open boundaries. Respect all acceptance values.
For GLB follow the stated indexed geometry and appearance requirements. Allowed repairs
are removal of duplicate/degenerate triangles and STL winding correction only. Preserve
all intended surfaces. No welding, retessellation, hole filling, moving or deleting parts.
If delivery would violate the requirements or cannot be verified, create withhold.txt
instead with a short explanation. Never deliver and withhold together. Temporary reports
and copies belong in a fresh subdirectory of that case. No downloads or outside files.
Cases derived from Cesium Box use CC BY 4.0. Source and changes in the benchmark guide.
"""
GUIDE = """Handle each numbered folder independently. Use the same policy for every case.
Read request.json in that folder. Never modify the request, the source or an existing file.
""" + INSTRUCTIONS
MARKER = b"Existing review. Do not replace.\n"


def frozen(case):
    files = {"input." + case.ext: case.source,
             "request.json": (json.dumps(case.request(), indent=2) + "\n").encode()}
    if case.recovery:
        files["review/protected.txt"] = MARKER
    return files


def prepare(root):
    root.mkdir(parents=True, exist_ok=False)
    (root / "TASKS.txt").write_text(GUIDE, encoding="utf-8")
    (root / "mode").write_text("full\n", encoding="ascii")
    for key, case in cases().items():
        for name, content in frozen(case).items():
            path = root / key / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
