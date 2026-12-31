"""Offline textured GLB example shared by the CLI and the setup probe."""

import json
import struct
import sys
import zlib

import numpy as np

from mesh_repair_advanced.glb_io import encode


def _texture():
    def chunk(name, buf):
        return (struct.pack(">I", len(buf)) + name + buf
                + struct.pack(">I", zlib.crc32(name + buf)))

    header = struct.pack(">2I5B", 2, 2, 8, 2, 0, 0, 0)
    pixels = bytes.fromhex("00 8899aa ccccff 00 cc0033 115577")
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
            + chunk(b"IDAT", zlib.compress(pixels)) + chunk(b"IEND", b""))


def textured_sample(*, seam=False, crossing=False):
    """Self-contained static GLB with nonconstant UVs and a four-color texture."""
    pos = [(0, 0, 0), (2, 0, 0), (0, 1, 0), (0, 0, 1.5)]
    uv = [(0, 0), (1, 0), (0, 1), (1, 1)]
    indices = [0, 2, 1, 0, 1, 3, 0, 3, 2, 1, 2, 3, 0, 2, 1]
    if seam:
        pos.append(pos[0])
        uv.append((0.5, 0.5))
        indices = [4, *indices[1:12]]
    if crossing:
        # A second shell grazes the bottom of the first tetrahedron.
        # One apex penetrates by 0.0004 units at an interior point of a face.
        pos = [(0, 0, 0), (2, 0, 0), (0, 1, 0), (0, 0, 1.5),
               (0, 0, 0), (0.1, 0.1, -1), (1.2, 0.1, -1),
               (0.1, 0.8, -1), (0.5, 0.3, 0.0004)]
        uv = [(0, 0), (1, 0), (0, 1), (1, 1), (0.5, 0.5),
              (0, 0), (1, 0), (0, 1), (1, 1)]
        base = [0, 2, 1, 0, 1, 3, 0, 3, 2, 1, 2, 3]
        indices = [4, *base[1:], *(i + 5 for i in base)]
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
            dict(bufferView=0, count=len(pos), componentType=5126, type="VEC3",
                 min=[0, 0, -1 if crossing else 0], max=[2, 1, 1.5]),
            dict(bufferView=1, count=len(pos), componentType=5126, type="VEC2"),
            dict(bufferView=2, count=len(indices), componentType=5123, type="SCALAR"),
        ],
        "images": [{"bufferView": 3, "mimeType": "image/png"}],
        "textures": [{"source": 0}],
        "materials": [{"pbrMetallicRoughness": {"baseColorTexture": {"index": 0}}}],
    }
    return encode(doc, bytes(buf))


def review(source, out_dir, *, lang, repair, as_json, **glb_options):
    """Use the same verified paths and verdict as mesh_auto_repair."""
    from mesh_repair_advanced.auto_repair import auto_repair

    data = auto_repair(source, output_dir=out_dir, mode="repair" if repair else "inspect",
                       language=lang, **glb_options)
    verdict = data["status"]
    if as_json:
        print(json.dumps(data, allow_nan=False, indent=2))
    else:
        note = "只验证几何，外观仍需人工检查" if lang == "zh" else "Geometry only. Review appearance separately."
        print(f"{verdict} · {note}")
        if data["export_verified"]:
            print(data["output_path"])
            if data["render_path"]:
                print(data["render_path"])
        if data["details"]:
            print(", ".join(data["details"]))
        print(data["report_path"])
    return {"ready": 0, "failed": 1, "needs_review": 3}[verdict]


def run_demo(options):
    try:
        root = options.out.expanduser()
        root.mkdir(parents=True, exist_ok=False)
        source = root / "textured.glb"
        with source.open("xb") as stream:
            stream.write(textured_sample())
        with (root / "seam.glb").open("xb") as stream:
            stream.write(textured_sample(seam=True))
        with (root / "crossing.glb").open("xb") as stream:
            stream.write(textured_sample(crossing=True))
        return review(source, root / "review", lang=options.lang, repair=True, as_json=options.json)
    except (OSError, RuntimeError, ValueError, TypeError, OverflowError) as exc:
        if options.json:
            print(json.dumps({"status": "error", "error": str(exc)}))
        else:
            print(str(exc), file=sys.stderr)
        return 2
