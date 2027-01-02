"""Bounded GLB 2 reader for static triangle QA. No URI or image decoding."""

from __future__ import annotations

from base64 import b64decode
from dataclasses import dataclass
import json
import struct

import numpy as np


MAX_BYTES = 256 * 1024**2
MAX_ELEMENTS = 8_000_000
_TYPES = {5120: "i1", 5121: "u1", 5122: "<i2", 5123: "<u2", 5125: "<u4", 5126: "<f4"}
_SIZES = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}


def _number(value):
    if type(value) is not int or value < 0:
        raise ValueError("Expected a non-negative GLB integer")
    return value


def _get(items, key):
    if not isinstance(items, list) or _number(key) >= len(items):
        raise ValueError("Invalid GLB array reference")
    return items[key]


def _object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate JSON field in GLB")
    return result


def _matrix(node):
    def vector(key, default):
        values = node.get(key, default)
        if (
            not isinstance(values, list)
            or len(values) != len(default)
            or any(type(v) not in (int, float) for v in values)
            or not np.isfinite(np.asarray(values, dtype=float)).all()
        ):
            raise ValueError(f"Invalid node {key}")
        return np.asarray(values, dtype=float)

    if "matrix" in node:
        if any(k in node for k in ("rotation", "translation", "scale")):
            raise ValueError("Cannot combine node matrix with TRS")
        m = vector("matrix", [0] * 16).reshape(4, 4).T
        if not np.array_equal(m[3], [0, 0, 0, 1]):
            raise ValueError("Node transform must be affine")
        return m
    m = np.eye(4)
    x, y, z, w = vector("rotation", [0, 0, 0, 1])
    if abs(x * x + y * y + z * z + w * w - 1) > 1e-5:
        raise ValueError("Expected a unit quaternion")
    m[:3, :3] = np.asarray(
        [
            [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
            [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
            [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
        ]
    ) * vector("scale", [1, 1, 1])
    m[:3, 3] = vector("translation", [0, 0, 0])
    return m


@dataclass
class Part:
    node: int
    mesh: int
    primitive: int
    material: int | None
    attrs: dict
    vertices: np.ndarray
    faces: np.ndarray
    transform: np.ndarray


def _image_type(head):
    if head.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if head.startswith(b"RIFF") and head[8:12] == b"WEBP":
        return "image/webp"
    if head.startswith(b"\xabKTX 20\xbb\r\n\x1a\n"):
        return "image/ktx2"
    return "unknown"


def _images(h, binary):
    # Validate inline payload encoding only. Never interpret the image or URI.
    mismatches = []
    for i, image in enumerate(h.get("images", [])):
        if "uri" in image:
            prefix, _, encoded = image["uri"].partition(",")
            if (
                "bufferView" in image
                or not encoded
                or prefix
                not in (
                    "data:image/png;base64",
                    "data:image/jpeg;base64",
                    "data:image/webp;base64",
                    "data:image/ktx2;base64",
                )
            ):
                raise ValueError(
                    "Only embedded images or local image data URIs are supported"
                )
            head = b64decode(encoded, validate=True)[:12]
            declared = prefix[5:].split(";")[0]
            declared_by = "uri"
        else:
            view = _get(h["bufferViews"], image["bufferView"])
            start = view.get("byteOffset", 0)
            head = bytes(binary[start : start + min(12, view["byteLength"])])
            declared = image.get("mimeType", "missing")
            declared_by = "mimeType"
        actual = _image_type(head)
        if actual != declared or image.get("mimeType", declared) != declared:
            row = dict(
                image=i,
                declared=str(declared)[:64],
                signature=actual,
                # Name the field a fixer has to edit: the URI media type or
                # the separate mimeType declaration. URI text stays out.
                field=declared_by if declared != actual else "mimeType",
            )
            if "mimeType" in image:
                row["mimeType"] = str(image["mimeType"])[:64]
            mismatches.append(row)
    for texture in h.get("textures", []):
        refs = [texture["source"]] if "source" in texture else []
        for name in ("EXT_texture_webp", "KHR_texture_basisu"):
            if name in texture.get("extensions", {}):
                refs.append(texture["extensions"][name]["source"])
        if not refs:
            raise ValueError("Texture has no embedded image source")
        for ref in refs:
            _get(h.get("images", []), ref)
        if "sampler" in texture:
            _get(h.get("samplers", []), texture["sampler"])
    return mismatches


class GLB:
    def __init__(self, raw):
        if not 28 <= len(raw) <= MAX_BYTES:
            raise ValueError("Expected GLB up to 256 MiB")
        magic, version, length, size, kind = struct.unpack_from("<4sIII4s", raw)
        if (
            (magic, version, length, kind) != (b"glTF", 2, len(raw), b"JSON")
            or size % 4
            or size > min(16 * 1024**2, length - 28)
        ):
            raise ValueError("Expected a GLB 2.0 header and JSON chunk up to 16 MiB")
        count, kind = struct.unpack_from("<I4s", raw, 20 + size)
        if count % 4 or kind != b"BIN\0" or 28 + size + count != length:
            raise ValueError("Expected one embedded BIN chunk")
        h = self.header = json.loads(
            raw[20 : 20 + size].decode("utf-8"), object_pairs_hook=_object
        )
        if h["asset"]["version"] != "2.0" or h.get("animations") or h.get("skins"):
            raise ValueError("Only static GLB 2.0 geometry is supported")
        if len(h["buffers"]) != 1 or "uri" in h["buffers"][0]:
            raise ValueError("External or data URI buffers are not supported")
        n = _number(h["buffers"][0]["byteLength"])
        if not n or not 0 <= count - n <= 3:
            raise ValueError("Invalid GLB buffer length")
        self.binary = memoryview(raw)[28 + size : 28 + size + n]
        for name in (
            "nodes",
            "meshes",
            "accessors",
            "bufferViews",
            "scenes",
            "buffers",
            "materials",
            "textures",
            "images",
            "samplers",
        ):
            items = h.get(name, [])
            if not isinstance(items, list) or any(
                not isinstance(item, dict) for item in items
            ):
                raise ValueError(f"Invalid GLB {name}")
        unsupported = set(h.get("extensionsRequired", [])) - {
            "KHR_materials_unlit",
            "EXT_mesh_manifold",
            "KHR_texture_transform",
            "EXT_texture_webp",
            "KHR_texture_basisu",
        }
        if unsupported:
            raise ValueError(
                f"Unsupported required glTF extension: {str(sorted(unsupported)[0])[:120]!r}"
            )
        for view in h["bufferViews"]:
            if (
                view["buffer"] != 0
                or _number(view.get("byteOffset", 0)) + _number(view["byteLength"]) > n
            ):
                raise ValueError("GLB bufferView outside embedded buffer")
            if "EXT_meshopt_compression" in view.get("extensions", {}):
                raise ValueError("Compressed meshes are not supported")
        self.image_mismatches = _images(h, self.binary)
        self.parts = list(self._parts())
        if not self.parts:
            raise ValueError("Selected GLB scene has no triangles")

    def _array(self, obj, rows, cols, code, *, packed=False):
        dtype = np.dtype(_TYPES[code])
        view = _get(self.header["bufferViews"], obj["bufferView"])
        offset = _number(obj.get("byteOffset", 0))
        start = view.get("byteOffset", 0) + offset
        width = cols * dtype.itemsize
        stride = _number(view.get("byteStride", width))
        if (
            ("byteStride" in view and (packed or stride % 4 or stride > 252))
            or stride < width
            or start % dtype.itemsize
        ):
            raise ValueError("Invalid GLB alignment or stride")
        if offset + (rows - 1) * stride + width > view["byteLength"]:
            raise ValueError("Accessor extends beyond bufferView")
        return np.ndarray(
            (rows, cols),
            dtype=dtype,
            buffer=self.binary,
            offset=start,
            strides=(stride, dtype.itemsize),
        )

    def accessor(self, index, *, indices=False, sparse=False):
        acc = _get(self.header["accessors"], index)
        rows = _number(acc["count"])
        cols, code = _SIZES[acc["type"]], acc["componentType"]
        if not 1 <= rows <= MAX_ELEMENTS * (3 if indices else 1):
            raise ValueError("GLB accessor exceeds geometry limit")
        if indices and (
            cols != 1 or code not in (5121, 5123, 5125) or acc.get("normalized")
        ):
            raise ValueError("Expected unsigned scalar indices")
        arr = self._array(acc, rows, cols, code, packed=indices)
        if "sparse" in acc:
            if not sparse:
                raise ValueError("Sparse attributes and render indices are unsupported")
            sp = acc["sparse"]
            n, idx = _number(sp["count"]), sp["indices"]
            if not 0 < n <= rows or idx["componentType"] not in (5121, 5123, 5125):
                raise ValueError("Invalid sparse index set")
            ids = self._array(idx, n, 1, idx["componentType"], packed=True).ravel()
            if ids[-1] >= rows or np.any(ids[1:] <= ids[:-1]):
                raise ValueError("Invalid sparse index sequence")
            arr = arr.copy()
            arr[ids] = self._array(sp["values"], n, cols, code, packed=True)
        if indices:
            if arr.max() == np.iinfo(arr.dtype).max and not sparse:
                raise ValueError("Primitive restart index is forbidden")
            return arr.ravel()
        if arr.dtype.kind == "f" and not np.isfinite(arr).all():
            raise ValueError("Non-finite GLB attribute")
        return arr

    def _parts(self):
        h = self.header
        roots = _get(h["scenes"], h.get("scene", 0))["nodes"]
        if not isinstance(roots, list) or len(roots) > 65536:
            raise ValueError("Invalid scene roots")
        seen = set()
        stack = [(idx, np.eye(4)) for idx in reversed(roots)]
        vertices = faces = bytes_used = 0
        while stack:
            idx, parent = stack.pop()
            node = _get(h["nodes"], idx)
            if idx in seen or len(seen) >= 65536:
                raise ValueError("Invalid or oversized GLB node tree")
            seen.add(idx)
            if "skin" in node or "EXT_mesh_gpu_instancing" in node.get(
                "extensions", {}
            ):
                raise ValueError("Skins and GPU instancing are unsupported")
            matrix = parent @ _matrix(node)
            if (
                not np.isfinite(matrix).all()
                or abs(matrix).max() > 1e50
                or np.linalg.det(matrix[:3, :3]) == 0
            ):
                raise ValueError("Invalid or singular GLB transform")
            if len(node.get("children", [])) + len(stack) > 65536:
                raise ValueError("Oversized GLB node tree")
            stack.extend(
                (child, matrix) for child in reversed(node.get("children", []))
            )
            if "mesh" not in node:
                continue
            mesh = _get(h["meshes"], node["mesh"])
            for number, prim in enumerate(mesh["primitives"]):
                if (
                    prim.get("mode", 4) != 4
                    or prim.get("targets")
                    or "KHR_draco_mesh_compression" in prim.get("extensions", {})
                ):
                    raise ValueError(
                        "Only uncompressed static triangle primitives are supported"
                    )
                if len(prim["attributes"]) > 64:
                    raise ValueError("Too many GLB attributes")
                attrs = {k: self.accessor(v) for k, v in prim["attributes"].items()}
                xyz = attrs["POSITION"]
                vertices += len(xyz)
                bytes_used += sum(v.nbytes for v in attrs.values())
                if vertices > MAX_ELEMENTS or bytes_used > 2 * MAX_BYTES:
                    raise ValueError("GLB instance data exceeds geometry limit")
                if (
                    xyz.shape[1] != 3
                    or xyz.dtype.kind != "f"
                    or any(len(v) != len(xyz) for v in attrs.values())
                ):
                    raise ValueError("Invalid POSITION or mismatched attribute counts")
                for key, val in attrs.items():
                    if (
                        key == "NORMAL" and (val.shape[1] != 3 or val.dtype.kind != "f")
                    ) or (key.startswith("TEXCOORD_") and val.shape[1] != 2):
                        raise ValueError("Invalid UV or normal accessor")
                mat = prim.get("material")
                if mat is not None:
                    material = _get(h["materials"], mat)
                    for group in (material, material.get("pbrMetallicRoughness", {})):
                        for key, info in group.items():
                            if key in (
                                "baseColorTexture",
                                "metallicRoughnessTexture",
                                "normalTexture",
                                "occlusionTexture",
                                "emissiveTexture",
                            ):
                                _get(h["textures"], info["index"])
                                uv = (
                                    info.get("extensions", {})
                                    .get("KHR_texture_transform", {})
                                    .get("texCoord", info.get("texCoord", 0))
                                )
                                if f"TEXCOORD_{_number(uv)}" not in attrs:
                                    raise ValueError(
                                        "Material references missing UV coordinates"
                                    )
                ids = (
                    self.accessor(prim["indices"], indices=True)
                    if "indices" in prim
                    else np.arange(len(xyz))
                )
                faces += len(ids) // 3
                if len(ids) % 3 or ids.max() >= len(xyz) or faces > MAX_ELEMENTS:
                    raise ValueError("Invalid or oversized GLB triangle list")
                world = xyz @ matrix[:3, :3].T + matrix[:3, 3]
                yield Part(
                    idx,
                    node["mesh"],
                    number,
                    mat,
                    attrs,
                    world,
                    ids.reshape(-1, 3).astype(np.int32),
                    matrix,
                )


def parse(raw):
    try:
        with np.errstate(over="raise", invalid="raise"):
            return GLB(raw)
    except (
        KeyError,
        IndexError,
        TypeError,
        AttributeError,
        ArithmeticError,
        RecursionError,
    ) as exc:
        raise ValueError("Malformed or unsupported GLB structure") from exc


def encode(header, binary):
    meta = json.dumps(
        header, ensure_ascii=True, separators=(",", ":"), allow_nan=False
    ).encode()
    meta += b" " * (-len(meta) % 4)
    binary += b"\0" * (-len(binary) % 4)
    return (
        struct.pack(
            "<4sIII4s", b"glTF", 2, 28 + len(meta) + len(binary), len(meta), b"JSON"
        )
        + meta
        + struct.pack("<I4s", len(binary), b"BIN\0")
        + binary
    )
