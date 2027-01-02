"""Local asset adapters. The SDK operates on geometry; attribute loss is explicit.

NPZ and STL need only NumPy. Other formats use trimesh lazily.
A Scene is flattened by geometry *instances*, applying each node's world transform.
Use the Blender adapter for live objects and .blend files.
"""

from __future__ import annotations

from contextlib import contextmanager
import json
import os
import tempfile
from pathlib import Path
from typing import Any

import numpy as np

from .dependencies import ASSET_FORMATS, ASSETS_INSTALL, BUILTIN_FORMATS, require_trimesh
from .models import MeshData
from .errors import DeliveryReviewError, RecoveryError
from .stl import binary_exact, check_stl, decode_stl, write_ascii_stl, write_stl

_FORMATS = {"." + ext for ext in BUILTIN_FORMATS + ASSET_FORMATS}


class AssetIOError(RecoveryError):
    code = "asset_io_error"


class ReadbackReviewError(DeliveryReviewError, AssetIOError):
    """A review-only saved mesh remains catchable as the existing I/O error."""


def _path(value: str | Path) -> Path:
    if not isinstance(value, (str, Path)) or not str(value):
        raise AssetIOError("Asset path must be a non-empty local path")
    if "://" in str(value):
        raise AssetIOError(
            "Provide a local asset path; URL fetching is not part of the SDK adapter"
        )
    path = Path(value).expanduser().resolve()
    if path.suffix.lower() == ".blend":
        raise AssetIOError(
            "For .blend assets run Blender and use mesh_repair_advanced.adapters.blender.from_object; loading an arbitrary .blend is not performed automatically"
        )
    if path.suffix.lower() not in _FORMATS:
        raise AssetIOError("Supported formats: " + ", ".join(sorted(_FORMATS)))
    return path


def _arrays(vertices: Any, faces: Any) -> tuple[np.ndarray, np.ndarray]:
    vertices = np.asarray(vertices)
    faces = np.asarray(faces)
    if vertices.ndim != 2 or vertices.shape[1:] != (3,) or not len(vertices):
        raise AssetIOError("vertices must have non-empty shape (N, 3)")
    if faces.ndim != 2 or faces.shape[1:] != (3,) or not len(faces):
        raise AssetIOError("faces must have non-empty shape (M, 3)")
    if (
        not np.issubdtype(vertices.dtype, np.number)
        or np.iscomplexobj(vertices)
        or not np.isfinite(vertices).all()
    ):
        raise AssetIOError("vertices must contain finite real coordinates")
    if (
        not np.issubdtype(faces.dtype, np.integer)
        or faces.min() < 0
        or faces.max() >= len(vertices)
    ):
        raise AssetIOError("faces must contain valid integer vertex indices")
    return np.array(vertices, dtype=np.float64, order="C", copy=True), np.array(
        faces, dtype=np.int64, order="C", copy=True
    )


def _trimesh():
    try:
        return require_trimesh()
    except ImportError as exc:
        raise AssetIOError(
            "GLB/glTF/OBJ/PLY geometry I/O needs trimesh>=4.0. "
            f"Run {ASSETS_INSTALL} in the server environment or use STL or geometry NPZ.",
            next_step=f"Run {ASSETS_INSTALL} in the server environment and restart it.",
            details={"dependency": "trimesh", "extra": "assets", "install": ASSETS_INSTALL},
        ) from exc


def _instances(source):
    if source.suffix.lower() == ".stl":
        try:
            solids, attributes = decode_stl(source.read_bytes())
        except (ValueError, OSError) as exc:
            raise AssetIOError(f"Cannot load {source.name}: {exc}") from exc
        for name, vertices, faces in solids:
            v, f = _arrays(vertices, faces)
            v[v == 0] = 0.0  # Canonicalize signed zero as in the preview Surface.
            yield name or source.stem, v, f, np.eye(4), attributes
        return

    trimesh = _trimesh()
    try:
        loaded = trimesh.load(str(source), process=False)
    except Exception as exc:
        raise AssetIOError(f"Cannot load {source.name}: {exc}") from exc
    if isinstance(loaded, trimesh.Trimesh):
        instances = [(source.stem, loaded, np.eye(4))]
    elif isinstance(loaded, trimesh.Scene):
        instances = []
        for node in sorted(loaded.graph.nodes_geometry):
            transform, geometry_name = loaded.graph[node]
            geometry = loaded.geometry[geometry_name]
            if isinstance(geometry, trimesh.Trimesh) and len(geometry.faces):
                instances.append((str(node), geometry, np.asarray(transform)))
    else:
        raise AssetIOError("Asset does not contain triangle mesh geometry")
    if not instances:
        raise AssetIOError("Asset has no non-empty triangle mesh instances")
    for name, geometry, transform in instances:
        v, f = _arrays(geometry.vertices, geometry.faces)
        v = trimesh.transform_points(v, transform)
        # Reflections invert winding when positions are baked into world space.
        if float(np.linalg.det(transform[:3, :3])) < 0:
            f = f[:, ::-1]
        attributes = set()
        visual_kind = getattr(getattr(geometry, "visual", None), "kind", None)
        if visual_kind:
            attributes.add(str(visual_kind))
        if getattr(geometry, "vertex_attributes", {}):
            attributes.add("vertex_attributes")
        if getattr(geometry, "face_attributes", {}):
            attributes.add("face_attributes")
        yield name, v, f, transform, attributes


def load_mesh(path: str | Path, *, geometry_only: bool = False) -> MeshData:
    """Load a local triangle asset without modifying its source.

    Attribute-bearing exchange assets require geometry_only=True, acknowledging
    that this geometry-only adapter will not preserve UV/material/color channels.
    Metadata records object ranges and transforms but is not a scene round-trip.
    """
    if not isinstance(geometry_only, bool):
        raise AssetIOError("geometry_only must be boolean")
    source = _path(path)
    if not source.is_file():
        raise AssetIOError(
            f"Input asset does not exist: {source}", code="input_not_found",
            next_step="Confirm the local file exists and correct input_path before retrying. Do not create a placeholder mesh.",
            details={"input_path": str(source)},
        )
    if source.suffix.lower() == ".npz":
        try:
            with np.load(source, allow_pickle=False) as data:
                names = data.files
                if len(set(names)) != len(names):
                    raise ValueError("Repeated array names in NPZ")
                vertices, faces = _arrays(data["vertices"], data["faces"])
                metadata = (
                    json.loads(str(data["metadata_json"].item()))
                    if "metadata_json" in data
                    else {}
                )
                extra_channels = sorted(
                    set(data.files) - {"vertices", "faces", "metadata_json"}
                )
        except (KeyError, ValueError, OSError, TypeError, EOFError) as exc:
            raise AssetIOError(f"Invalid geometry NPZ: {exc}") from exc
        if not isinstance(metadata, dict):
            raise AssetIOError("metadata_json must contain a JSON object")
        blender_source = metadata.get("blender_source", {})
        if not isinstance(blender_source, dict):
            raise AssetIOError("NPZ blender_source metadata must be a JSON object")
        materials = blender_source.get("materials", [])
        if not isinstance(materials, list) or any(
            name is not None and not isinstance(name, str) for name in materials
        ):
            raise AssetIOError(
                "NPZ blender_source.materials must be a JSON array of names or nulls"
            )
        if extra_channels and not geometry_only:
            raise AssetIOError(
                "NPZ has additional channels ("
                + ", ".join(extra_channels)
                + "). Set geometry_only=True to explicitly omit them"
            )
        metadata = dict(metadata)
        if extra_channels:
            metadata["source_attributes"] = extra_channels
            metadata["geometry_only"] = True
        metadata["source_path"] = str(source)
        return MeshData(vertices=vertices, faces=faces, metadata=metadata)
    parts, triangles, ranges, attributes = [], [], [], set()
    vertex_offset, face_offset = 0, 0
    for name, v, f, transform, channels in _instances(source):
        attributes.update(channels)
        ranges.append(
            {
                "name": name,
                "vertex_start": vertex_offset,
                "vertex_count": len(v),
                "face_start": face_offset,
                "face_count": len(f),
                "world_transform": transform.tolist(),
            }
        )
        parts.append(v)
        triangles.append(f + vertex_offset)
        vertex_offset += len(v)
        face_offset += len(f)
    if source.suffix.lower() == ".stl" and len(ranges) > 1 and not geometry_only:
        raise AssetIOError(
            "Multiple STL solids require Blender or explicit geometry_only=True"
        )
    if (attributes or len(ranges) > 1) and not geometry_only:
        raise AssetIOError(
            "Asset has attributes or multiple scene instances ("
            + ", ".join(sorted(attributes))
            + "). Use the Blender adapter to preserve supported attributes/objects, or explicitly set geometry_only=True"
        )
    metadata = {
        "source_path": str(source),
        "coordinate_space": "asset_world",
        "geometry_only": True,
        "source_attributes": sorted(attributes),
        "source_objects": ranges,
        "warnings": [
            "Scene hierarchy and attribute channels are not retained by the geometry adapter"
        ]
        if attributes or len(ranges) > 1
        else [],
    }
    return MeshData(
        vertices=np.concatenate(parts),
        faces=np.concatenate(triangles),
        metadata=metadata,
    )


def save_mesh(mesh: MeshData, path: str | Path, *, overwrite: bool = False) -> Path:
    """Atomically write a geometry result; never overwrite its recorded input."""
    with staged_mesh(mesh, path, overwrite=overwrite) as (target, _):
        return target


@contextmanager
def staged_mesh(mesh: MeshData, path: str | Path, *, overwrite: bool):
    """Publish only after the caller has accepted the decoded STL, if present."""
    if not isinstance(overwrite, bool):
        raise AssetIOError("overwrite must be boolean")
    target = _path(path)
    source = mesh.metadata.get("source_path")
    if source and target == Path(source).expanduser().resolve():
        raise AssetIOError("Output must differ from input, including symlink aliases")
    if target.exists() and not overwrite:
        raise AssetIOError(
            f"Output already exists: {target}", code="output_exists",
            next_step="Choose a fresh output path. The existing file was not changed.",
            details={"output_path": str(target)},
        )
    blender_source = mesh.metadata.get("blender_source", {})
    if (
        isinstance(blender_source, dict)
        and (
            blender_source.get("uv_layers") or any(blender_source.get("materials", []))
        )
        and mesh.metadata.get("geometry_only") is not True
    ):
        raise AssetIOError(
            "Geometry export would discard Blender UV/material data. Use apply_to_object to preserve attributes, or explicitly set mesh.metadata['geometry_only']=True"
        )
    vertices, faces = _arrays(mesh.vertices, mesh.faces)
    target.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(
        prefix=".mesh-repair-", suffix=target.suffix, dir=target.parent
    )
    os.close(descriptor)
    temporary_path = Path(temporary)
    try:
        decoded = None
        if target.suffix.lower() == ".npz":
            with temporary_path.open("wb") as output:
                np.savez_compressed(
                    output,
                    vertices=vertices,
                    faces=faces,
                    metadata_json=np.asarray(
                        json.dumps(mesh.metadata, allow_nan=False)
                    ),
                )
        elif target.suffix.lower() == ".stl":
            # Preserve every retained coordinate when repairing an STL. Cross-format
            # conversions retain the binary writer and their existing contract checks.
            from_stl = source and Path(source).suffix.lower() == ".stl"
            ascii_output = from_stl and not binary_exact(vertices)
            if ascii_output:
                write_ascii_stl(temporary_path, vertices, faces)
            else:
                write_stl(temporary_path, vertices, faces)
            decoded = load_mesh(temporary_path)
            decoded.metadata["stl_readback"] = check_stl(
                vertices, faces, decoded, encoding="ascii" if ascii_output else "binary"
            )
        elif target.suffix.lower() == ".gltf":
            # trimesh exports glTF as multiple sidecar files. Atomic, self-contained
            # GLB is supported instead; no partial directory writes are attempted.
            raise AssetIOError(
                "Export .glb rather than .gltf to produce a single self-contained output"
            )
        else:
            trimesh = _trimesh()
            trimesh.Trimesh(vertices=vertices, faces=faces, process=False).export(
                str(temporary_path), file_type=target.suffix[1:].lower()
            )
        yield target, decoded
        if overwrite:
            os.replace(temporary_path, target)
        else:
            # Link creation fails atomically if another writer created the target.
            os.link(temporary_path, target)
            temporary_path.unlink()
    except Exception as exc:
        if isinstance(exc, RecoveryError):
            raise
        if isinstance(exc, FileExistsError):
            raise AssetIOError(
                f"Output already exists: {target}", code="output_exists",
                next_step="Choose a fresh output path. Another writer created this destination.",
                details={"output_path": str(target)},
            ) from exc
        raise AssetIOError(f"Cannot write {target.name}: {exc}") from exc
    finally:
        temporary_path.unlink(missing_ok=True)
