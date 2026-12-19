"""Local triangle geometry formats. Rich scenes belong in the Blender adapter."""

from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
from zipfile import BadZipFile

import numpy as np

from .geometry import Surface


def _obj(text: str) -> Surface:
    points, triangles = [], []
    for line_number, line in enumerate(text.splitlines(), 1):
        tokens = line.partition("#")[0].split()
        if not tokens:
            continue
        keyword, *values = tokens
        if keyword == "v" and len(values) == 3:
            points.append(tuple(map(float, values)))
        elif (
            keyword == "f"
            and len(values) == 3
            and all("/" not in value for value in values)
        ):
            face = []
            for value in values:
                index = int(value)
                if index == 0:
                    raise ValueError(f"OBJ line {line_number}: indices start at one")
                absolute = index - 1 if index > 0 else len(points) + index
                if not 0 <= absolute < len(points):
                    raise ValueError(
                        f"OBJ line {line_number}: vertex index out of range"
                    )
                face.append(absolute)
            triangles.append(face)
        else:
            raise ValueError(
                f"OBJ line {line_number}: expected plain 'v' or triangular 'f'. Use Blender for attributes, groups or polygons."
            )
    return Surface(points, triangles)


def _stl(data: bytes) -> Surface:
    from mesh_repair_advanced.stl import decode_stl

    solids, attributes = decode_stl(data)
    if attributes:
        raise ValueError("Binary STL has attributes. Use Blender for this asset.")
    if len(solids) != 1:
        raise ValueError(
            "Multiple STL solids require an explicit scene import in Blender"
        )
    _, points, triangles = solids[0]
    return Surface(points, triangles)


def _load_npz(source: Path) -> Surface:
    try:
        with source.open("rb") as stream:
            archive = np.load(stream, allow_pickle=False)
            if not isinstance(archive, np.lib.npyio.NpzFile):
                raise ValueError(
                    "Expected an NPZ archive containing vertices and faces"
                )
            with archive as arrays:
                names = set(arrays.files)
                if len(names) != len(arrays.files):
                    raise ValueError("Repeated array names in NPZ")
                if names not in (
                    {"vertices", "faces"},
                    {"vertices", "faces", "metadata_json"},
                ):
                    raise ValueError(
                        "Expected a geometry-only NPZ containing vertices and faces; review extra channels first."
                    )
                if "metadata_json" in names:
                    raw = arrays["metadata_json"]
                    if raw.shape != () or raw.dtype.kind not in {"U", "S"}:
                        raise ValueError("metadata_json must be scalar JSON text")
                    metadata = json.loads(raw.item())
                    if type(metadata) is not dict or metadata != {}:
                        raise ValueError(
                            "NPZ contains metadata this geometry-only reader cannot retain. Use the original runtime."
                        )
                return Surface(arrays["vertices"], arrays["faces"])
    except (BadZipFile, EOFError) as exc:
        raise ValueError(
            "Incomplete or corrupt NPZ archive; re-export the geometry file"
        ) from exc


def load_mesh(path) -> Surface:
    source = Path(path).expanduser()
    kind = source.suffix.lower()
    if kind == ".npz":
        return _load_npz(source)
    if kind == ".obj":
        return _obj(source.read_text(encoding="utf-8"))
    if kind == ".stl":
        return _stl(source.read_bytes())
    if kind == ".json":
        body = json.loads(source.read_text(encoding="utf-8"))
        if not isinstance(body, dict) or set(body) != {"vertices", "faces"}:
            raise ValueError("Expected vertices and faces in mesh JSON")
        return Surface(body["vertices"], body["faces"])
    raise ValueError("Input must be plain triangle OBJ, STL, geometry NPZ or mesh JSON")


def save_mesh(surface: Surface, path) -> Path:
    """Publish only a newly created file whose round-trip geometry matches."""
    target = Path(path).expanduser().absolute()
    if target.suffix.lower() not in {".npz", ".obj", ".json"}:
        raise ValueError("Write a lossless triangle OBJ, NPZ or mesh JSON file")
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        staged = Path(temp) / target.name
        if target.suffix.lower() == ".obj":
            with staged.open("w", encoding="ascii") as stream:
                for point in surface.points:
                    print("v", *point, file=stream)
                for face in surface.triangles:
                    print("f", *(v + 1 for v in face), file=stream)
        elif target.suffix.lower() == ".npz":
            with staged.open("wb") as stream:
                np.savez_compressed(
                    stream, vertices=surface.points, faces=surface.triangles
                )
        else:
            staged.write_text(
                json.dumps(
                    {"vertices": surface.points, "faces": surface.triangles},
                    allow_nan=False,
                )
            )
        if load_mesh(staged).digest != surface.digest:
            raise ValueError("Export did not retain exact triangle geometry")
        os.link(staged, target)
    return target
