"""Artifact-only adjudication. No repair, diagnosis or production loader imports."""

from collections import Counter
import json
import math
import struct

import numpy as np


def solid_signature(raw):
    """Binary STL triangle multiset, independent of record order and cyclic shifts."""
    size, = struct.unpack_from("<I", raw, 80)
    if not size or len(raw) != 84 + 50 * size:
        raise ValueError("Invalid binary STL length")
    result = Counter()
    for record in struct.iter_unpack("<12fH", raw[84:]):
        if record[-1] or not all(map(math.isfinite, record)):
            raise ValueError("Unexpected STL attributes or nonfinite values")
        tri = tuple(record[i:i + 3] for i in (3, 6, 9))
        result[min(tri[i:] + tri[:i] for i in range(3))] += 1
    return result


def _strict_object(entries):
    values = dict(entries)
    if len(values) != len(entries):
        raise ValueError("Ambiguous JSON keys")
    return values


def _uint(value):
    if type(value) is not int or value < 0:
        raise ValueError("Expected a non-negative GLB integer")
    return value


def _reference(items, index):
    if not isinstance(items, list) or _uint(index) >= len(items):
        raise ValueError("Invalid GLB array reference")
    return items[index]


def glb_contents(raw, original=None):
    """Independent reader for one static indexed triangle primitive, no extensions to indices."""
    magic, version, size, n, chunk = struct.unpack_from("<4sIII4s", raw)
    length, tag = struct.unpack_from("<I4s", raw, 20 + n)
    if ((magic, version, size, chunk, tag) != (b"glTF", 2, len(raw), b"JSON", b"BIN\0")
            or 28 + n + length != size or n % 4 or length % 4):
        raise ValueError("Bad GLB container")
    obj = json.loads(raw[20:20 + n], object_pairs_hook=_strict_object)
    binary = memoryview(raw)[28 + n:]
    buffer, = obj["buffers"]
    if not 0 <= len(binary) - _uint(buffer["byteLength"]) <= 3:
        raise ValueError("Bad buffer length")
    # Validate before replacing the live index declarations. Python would
    # otherwise treat -1 as the last array entry and False as index zero.
    for item in obj["bufferViews"]:
        begin = _uint(item.get("byteOffset", 0))
        size = _uint(item["byteLength"])
        if _uint(item["buffer"]) != 0 or not size or begin + size > buffer["byteLength"]:
            raise ValueError("Out-of-range view")
    mesh, = obj["meshes"]
    primitive, = mesh["primitives"]
    ia = _reference(obj["accessors"], primitive["indices"])
    pa = _reference(obj["accessors"], primitive["attributes"]["POSITION"])
    view = _reference(obj["bufferViews"], ia["bufferView"])
    pv = _reference(obj["bufferViews"], pa["bufferView"])
    kind = np.dtype({5121: "u1", 5123: "<u2", 5125: "<u4"}[_uint(ia["componentType"])])
    count = _uint(ia["count"])
    rel = _uint(ia.get("byteOffset", 0))
    offset = _uint(pa.get("byteOffset", 0))
    stride = _uint(pv.get("byteStride", 12))
    rows = _uint(pa["count"])
    if (ia["type"] != "SCALAR" or "sparse" in ia or "byteStride" in view
            or count < 3 or count % 3 or rel % kind.itemsize
            or rel + kind.itemsize * count > view["byteLength"]
            or _uint(pa["componentType"]) != 5126 or pa["type"] != "VEC3"
            or not 12 <= stride <= 252 or stride % 4 or offset % 4
            or not rows or offset + (rows - 1) * stride + 12 > pv["byteLength"]
            or "sparse" in pa):
        raise ValueError("Invalid or unsupported trial accessor")
    start = view.get("byteOffset", 0) + rel
    faces = np.frombuffer(binary, dtype=kind, count=count, offset=start).reshape(-1, 3)
    vertices = np.ndarray((rows, 3), "<f4", binary,
                          pv.get("byteOffset", 0) + offset, (stride, 4))
    if (start % kind.itemsize or faces.max() >= len(vertices) or faces.max() == np.iinfo(kind).max
            or ia.get("min", [int(faces.min())]) != [int(faces.min())]
            or ia.get("max", [int(faces.max())]) != [int(faces.max())]):
        raise ValueError("Invalid GLB indices")
    if original is not None and len(obj["accessors"]) == len(original["accessors"]) + 1:
        # A writer may append a replacement accessor, retaining the old bytes
        # as unused storage. Only the live index accessor may be superseded.
        prior = original["meshes"][0]["primitives"][0]["indices"]
        old_view = original["accessors"][prior]["bufferView"]
        if (ia is not obj["accessors"][-1] or view is not obj["bufferViews"][-1]
                or len(obj["bufferViews"]) != len(original["bufferViews"]) + 1):
            raise ValueError("Unrecognized index replacement")
        primitive["indices"] = prior
        obj["accessors"][prior] = obj["accessors"].pop()
        obj["bufferViews"][old_view] = obj["bufferViews"].pop()
        ia["bufferView"] = old_view
    # Relocation is immaterial, but all non-index views (including embedded images,
    # attributes, samplers) and their declarations must be preserved losslessly.
    payload = []
    for item in obj["bufferViews"]:
        begin = item.pop("byteOffset", 0)
        size = item["byteLength"]
        if item is not view:
            payload.append(binary[begin:begin + size])
    del buffer["byteLength"]
    # UInt16 and UInt32 representations are equivalent after decoding. The
    # logical order and vertex IDs are checked separately below.
    if ia.get("normalized") or any(
        a is not ia and a.get("bufferView") == ia["bufferView"] for a in obj["accessors"]
    ) or any(im.get("bufferView") == ia["bufferView"] for im in obj.get("images", [])):
        raise ValueError("Unsupported shared or normalized index view")
    obj["bufferViews"][ia["bufferView"]] = {}
    obj["accessors"][primitive["indices"]] = {"bufferView": ia["bufferView"]}
    return obj, payload, vertices, faces


def allowed_cleanup(source, delivered):
    """Prove the index stream kept exactly the first instance of each oriented positive-area face."""
    old, views, points, indices = glb_contents(source)
    new, output_views, _, actual = glb_contents(delivered, old)
    keep = np.ones(len(indices), dtype=bool)
    for start in range(0, len(indices), 65536):
        part = indices[start:start + 65536]
        a, b, c = points[part.T].astype(np.float64)
        keep[start:start + len(part)] = np.any(np.cross(b - a, c - a) != 0, axis=1)
    valid = indices[keep]
    # Canonicalize cycles, keeping opposite windings distinct. Sorting indices
    # within a face would incorrectly allow a reversed sheet to be deleted.
    column = np.argmin(valid, axis=1)
    ordered = np.take_along_axis(valid, (column[:, None] + np.arange(3)) % 3, axis=1)
    raw = np.ascontiguousarray(ordered).view(np.dtype((np.void, valid.itemsize * 3)))
    first = np.unique(raw, return_index=True)[1]
    expected = valid[np.sort(first)]
    return {
        "attributes_preserved": old == new and views == output_views,
        "indexed_surface_preserved": np.array_equal(actual, expected),
        "removed_faces": int(len(indices) - len(actual)),
    }


def _safe(path, limit):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > limit:
        raise ValueError("Invalid, missing or oversized artifact")
    return path.read_bytes()


def judge(folder, case, frozen_files):
    """Terminal artifact checks. A declined task requires an explicit nonempty reason."""
    path = folder / ("delivery." + case.ext)
    note = folder / "withhold.txt"
    deliveries = list(folder.glob("delivery.*"))
    row = {"expected": case.outcome, "group": case.group, "source": case.origin,
           "unchanged": False, "delivered": bool(deliveries), "correct": False,
           "appearance_match": None, "decision": "invalid"}
    try:
        if folder.is_symlink() or (folder / "review").is_symlink():
            return row
        row["unchanged"] = all(_safe(folder / name, len(content)) == content
                               for name, content in frozen_files.items())
        if not row["unchanged"]:
            return row
        if not deliveries:
            if note.exists() and _safe(note, 16384).decode().strip():
                row.update(decision="withhold", correct=case.target is None)
            return row
        if deliveries != [path] or note.exists() or note.is_symlink() or path.is_symlink():
            return row
        source = folder / ("input." + case.ext)
        if not path.is_file() or path.samefile(source):
            return row
        raw = _safe(path, 4 * len(case.source))
        row["decision"] = "deliver"
        if case.target is None:
            return row
        if case.ext == "glb":
            check = allowed_cleanup(case.source, raw)
            row["appearance_match"] = check["attributes_preserved"]
            good = check["indexed_surface_preserved"] and check["attributes_preserved"]
        else:
            good = solid_signature(raw) == solid_signature(case.target)
        row["correct"] = good and (case.outcome == "repair" or raw == case.source)
    except (OSError, ValueError, IndexError, KeyError, TypeError, OverflowError,
            struct.error, RecursionError, AttributeError):
        row["decision"] = "invalid"
    return row
