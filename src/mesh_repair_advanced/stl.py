"""Shared STL geometry, lossless ASCII output and binary export."""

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


def _binary_count(header, size):
    # A binary header can begin with "solid". Use the record count instead.
    if len(header) >= 84:
        count = struct.unpack_from("<I", header, 80)[0]
        if size == 84 + 50 * count:
            return count
    return None


def stl_encoding(path):
    with path.open("rb") as stream:
        count = _binary_count(stream.read(84), path.stat().st_size)
    return "binary" if count is not None else "ascii"


def decode_stl(data: bytes):
    """Return ordered (name, points, faces) solids and any attribute channels."""
    attributes = set()
    count = _binary_count(data, len(data))
    if count is not None:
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


def binary_exact(vertices):
    """Can all of these float64 positions survive a binary STL round trip?"""
    with np.errstate(over="ignore", under="ignore"):
        for start in range(0, len(vertices), _BATCH):
            block = vertices[start : start + _BATCH]
            if not np.array_equal(block, block.astype(np.float32)):
                return False
    return True


def write_ascii_stl(path, vertices, faces):
    """Stream correctly rounded decimal representations of the input float64s."""
    with path.open("w", encoding="ascii", newline="\n") as stream:
        stream.write("solid mesh_repair\n")
        for start in range(0, len(faces), _BATCH):
            triangles = vertices[faces[start : start + _BATCH]]
            normals = _normals(triangles)
            lengths = np.linalg.norm(normals, axis=1, keepdims=True)
            if not np.isfinite(lengths).all():
                raise ValueError("Cannot resolve STL facet normals at this scale")
            np.divide(normals, lengths, out=normals, where=lengths > 0)
            for normal, triangle in zip(normals, triangles):
                # Python float repr round-trips to the same IEEE-754 value.
                stream.write("  facet normal %r %r %r\n    outer loop\n" % tuple(normal.tolist()))
                for point in triangle.tolist():
                    stream.write("      vertex %r %r %r\n" % tuple(point))
                stream.write("    endloop\n  endfacet\n")
        stream.write("endsolid mesh_repair\n")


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


def check_stl(vertices, faces, decoded, *, encoding="binary"):
    """Allow renumbering and unused vertex loss, but no seam welding or flips."""
    if encoding not in ("ascii", "binary"):
        raise ValueError("Unknown STL encoding")
    if len(decoded.faces) != len(faces):
        raise ValueError("STL readback changed the face count")
    # The decoder assigns one index per exact position. Paired corners must
    # induce a bijection between the two sets of referenced vertex indices.
    if len(decoded.vertices) != len(np.unique(faces)):
        raise ValueError(
            "STL readback changed vertex sharing. Coincident or float32-rounded "
            "positions can merge distinct vertices. Use NPZ to retain indices."
        )
    max_displacement = 0.0
    for start in range(0, len(faces), _BATCH):
        block = slice(start, start + _BATCH)
        source = vertices[faces[block]]
        actual = decoded.vertices[decoded.faces[block]]
        expected = source if encoding == "ascii" else source.astype(np.float32)
        if not np.array_equal(expected, actual):
            raise ValueError("STL readback changed triangle coordinates or winding")
        if encoding == "binary" and not np.array_equal(source, actual):
            delta = actual - source
            distances = np.hypot(np.hypot(delta[..., 0], delta[..., 1]), delta[..., 2])
            max_displacement = max(max_displacement, float(distances.max()))
        before, after = _normals(source), _normals(actual)
        if np.any(
            np.any(before != 0, axis=1) & (np.einsum("ij,ij->i", before, after) <= 0)
        ):
            raise ValueError("STL float32 rounding collapsed or flipped a triangle")
    return {
        "encoding": encoding,
        "exact_coordinates": max_displacement == 0.0,
        "max_vertex_displacement": max_displacement,
    }
