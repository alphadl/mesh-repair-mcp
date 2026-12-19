"""STL geometry shared by the preview and advanced readers and binary export."""

from io import BytesIO, TextIOWrapper
import struct

import numpy as np


def _indexed(facets, corner_count=-1):
    # STL stores independent corners. Recover the first-occurrence index of
    # each exact position within this solid only. Never filter or reorder faces.
    positions = {}
    indices = (
        positions.setdefault(point, len(positions))
        for corners in facets
        for point in corners
    )
    triangles = np.fromiter(indices, dtype=np.int64, count=corner_count).reshape(-1, 3)
    if not len(triangles):
        raise ValueError("Empty STL solid")
    return np.asarray(list(positions)), triangles


def _binary_facets(data, attributes):
    for facet in struct.iter_unpack("<12fH", memoryview(data)[84:]):
        if facet[-1]:
            attributes.add("face_attributes")
        yield facet[3:6], facet[6:9], facet[9:12]


def _ascii_facets(lines):
    for line in lines:
        row = line.lower().split()
        if row[0] == "endsolid":
            return
        if (
            row[:2] != ["facet", "normal"]
            or len(row) != 5
            or next(lines, "").lower().split() != ["outer", "loop"]
        ):
            raise ValueError("Malformed STL facet")
        corners = []
        for _ in range(3):
            vertex = next(lines, "").split()
            if len(vertex) != 4 or vertex[0].lower() != "vertex":
                raise ValueError("Malformed STL vertex")
            corners.append(tuple(map(float, vertex[1:])))
        end_loop = next(lines, "").strip().lower()
        end_facet = next(lines, "").strip().lower()
        if end_loop != "endloop" or end_facet != "endfacet":
            raise ValueError("Incomplete STL facet")
        yield corners
    raise ValueError("Incomplete STL solid")


def decode_stl(data: bytes):
    """Return ordered (name, points, faces) solids and any attribute channels."""
    attributes = set()
    # A binary header can begin with "solid". Use the record count instead.
    count = struct.unpack_from("<I", data, 80)[0] if len(data) >= 84 else 0
    if len(data) == 84 + 50 * count:
        header = data[:80].upper()
        if b"COLOR=" in header or b"MATERIAL=" in header:
            attributes.add("header_attributes")
        points, faces = _indexed(_binary_facets(data, attributes), count * 3)
        return [("", points, faces)], attributes

    solids = []
    with TextIOWrapper(BytesIO(data), encoding="utf-8-sig") as stream:
        lines = (line for line in stream if line.strip())
        for line in lines:
            tag, *name = line.split(maxsplit=1)
            if tag.lower() != "solid":
                raise ValueError("Invalid STL header")
            points, faces = _indexed(_ascii_facets(lines))
            solids.append((name[0].strip() if name else "", points, faces))
    if not solids:
        raise ValueError("Invalid STL header")
    return solids, attributes


_FACET = np.dtype([("normal", "<f4", 3), ("points", "<f4", (3, 3)), ("attr", "<u2")])
_BATCH = 65536


def _normals(triangles):
    a, b, c = triangles.transpose(1, 0, 2)
    return np.cross(b - a, c - a)


def write_stl(path, vertices, faces):
    """Compute facet normals on the actual float32 coordinates being written."""
    with path.open("wb") as stream:
        stream.write(struct.pack("<80sI", b"Mesh Repair MCP", len(faces)))
        for start in range(0, len(faces), _BATCH):
            block = faces[start : start + _BATCH]
            records = np.zeros(len(block), dtype=_FACET)
            with np.errstate(over="ignore"):
                records["points"] = vertices[block]
            if not np.isfinite(records["points"]).all():
                raise ValueError("STL coordinates exceed the float32 range")
            normals = _normals(records["points"].astype(np.float64))
            lengths = np.linalg.norm(normals, axis=1, keepdims=True)
            np.divide(normals, lengths, out=records["normal"], where=lengths > 0)
            stream.write(records.tobytes())


def check_stl(vertices, faces, decoded):
    """Allow renumbering and unused vertex loss, but no seam welding or flips."""
    if len(decoded.faces) != len(faces):
        raise ValueError("STL readback changed the face count")
    # The decoder assigns one index per exact position. Paired corners must
    # induce a bijection between the two sets of referenced vertex indices.
    if len(decoded.vertices) != len(np.unique(faces)):
        raise ValueError(
            "STL readback changed vertex sharing. Coincident or float32-rounded "
            "positions can merge distinct vertices. Use NPZ to retain indices."
        )
    for start in range(0, len(faces), _BATCH):
        block = slice(start, start + _BATCH)
        source = vertices[faces[block]]
        actual = decoded.vertices[decoded.faces[block]]
        if not np.array_equal(source.astype(np.float32), actual):
            raise ValueError("STL readback changed triangle coordinates or winding")
        before, after = _normals(source), _normals(actual)
        if np.any(
            np.any(before != 0, axis=1) & (np.einsum("ij,ij->i", before, after) <= 0)
        ):
            raise ValueError("STL float32 rounding collapsed or flipped a triangle")
