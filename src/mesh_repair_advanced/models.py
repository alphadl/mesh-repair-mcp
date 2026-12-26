"""Backend-independent geometry, task constraints and serializable outcomes."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import asdict, dataclass, field
import hashlib
import json
from typing import Any

import numpy as np


class BackendUnavailable(RuntimeError):
    """An optional geometry kernel is not installed in this interpreter."""


class ExecutionError(RuntimeError):
    """Preserve structured remote/runtime failures, including uncertain live jobs."""

    def __init__(self, error):
        self.details = deepcopy(error)
        self.code = error.get("code", "execution_error")
        super().__init__(error.get("message", "Runtime operation failed"))


@dataclass
class MeshData:
    """Triangle geometry in one coordinate space; metadata is JSON, not live bpy data.

    Asset adapters own materials, UVs and scene structure. This container does not
    pretend to transport those attributes through a topology-changing operation.
    """

    vertices: np.ndarray
    faces: np.ndarray
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self):
        vertices, faces = np.asarray(self.vertices), np.asarray(self.faces)
        if vertices.ndim != 2 or vertices.shape[1:] != (3,) or not len(vertices):
            raise ValueError("vertices must have non-empty shape (N, 3)")
        if not np.issubdtype(vertices.dtype, np.number) or np.iscomplexobj(vertices):
            raise ValueError("vertices must contain real numbers")
        if faces.ndim != 2 or faces.shape[1:] != (3,) or not len(faces):
            raise ValueError("faces must have non-empty triangular shape (M, 3)")
        if not np.issubdtype(faces.dtype, np.integer):
            raise ValueError("face indices must be integers")
        if not np.isfinite(vertices).all():
            raise ValueError("vertices contain non-finite coordinates")
        if faces.min() < 0 or faces.max() >= len(vertices):
            raise ValueError("face indices are outside the vertex array")
        if not isinstance(self.metadata, dict):
            raise ValueError("metadata must be a JSON object")
        json.dumps(self.metadata, allow_nan=False)
        self.vertices = np.array(vertices, dtype=np.float64, order="C", copy=True)
        self.faces = np.array(faces, dtype=np.int64, order="C", copy=True)
        self.metadata = deepcopy(self.metadata)

    def copy(self) -> MeshData:
        return MeshData(self.vertices, self.faces, self.metadata)

    def fingerprint(self) -> str:
        digest = hashlib.sha256()
        for array in (self.vertices.astype("<f8"), self.faces.astype("<i8")):
            digest.update(str(array.shape).encode())
            digest.update(array.tobytes())
        return digest.hexdigest()


@dataclass(frozen=True)
class RepairPolicy:
    """Explicit task intent. Geometry source (LLM or DiT) is not an intent."""

    require_closed: bool = False
    allow_fill_holes: bool = False
    allow_voxel_remesh: bool = False
    allow_component_removal: bool = False
    allow_union: bool = False
    allow_shape_edit: bool = False
    allow_topology_change: bool = False
    allow_solidify: bool = False
    allow_decimation: bool = False
    protected_vertices: tuple[int, ...] = ()
    geometry_only: bool = False
    max_steps: int = 8
    max_displacement_ratio: float = 0.05
    max_faces_ratio: float = 4.0
    max_vertices: int = 8_000_000
    max_faces: int = 8_000_000

    def __post_init__(self):
        for key in (
            "require_closed",
            "allow_fill_holes",
            "allow_voxel_remesh",
            "allow_component_removal",
            "allow_union",
            "geometry_only",
            "allow_shape_edit",
            "allow_topology_change",
            "allow_solidify",
            "allow_decimation",
        ):
            if type(getattr(self, key)) is not bool:
                raise ValueError(f"{key} must be boolean")
        if not isinstance(self.protected_vertices, (tuple, list)) or any(
            type(v) is not int or v < 0 for v in self.protected_vertices
        ):
            raise ValueError(
                "protected_vertices must contain non-negative integer vertex indices"
            )
        object.__setattr__(
            self, "protected_vertices", tuple(sorted(set(self.protected_vertices)))
        )
        for key in ("max_steps", "max_vertices", "max_faces"):
            value = getattr(self, key)
            if type(value) is not int or value <= 0:
                raise ValueError(f"{key} must be a positive integer")
        if self.max_steps > 100:
            raise ValueError("max_steps must not exceed 100")
        for key in ("max_displacement_ratio", "max_faces_ratio"):
            value = getattr(self, key)
            if (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not np.isfinite(value)
                or value < 0
            ):
                raise ValueError(f"{key} must be a finite non-negative number")
        if self.max_faces_ratio < 1:
            raise ValueError("max_faces_ratio must be at least 1")

    @classmethod
    def for_profile(cls, profile: str = "surface", **overrides) -> RepairPolicy:
        profiles = {
            "surface": {},
            "solid": {"require_closed": True, "allow_fill_holes": True},
            # AIGC presets express a solid target, not permission to discard parts.
            "aigc": {
                "require_closed": True,
                "allow_fill_holes": True,
                "allow_voxel_remesh": True,
            },
        }
        if profile not in profiles:
            raise ValueError("profile must be surface, solid or aigc")
        return cls(**(profiles[profile] | overrides))

    def to_dict(self):
        return asdict(self)


@dataclass
class RepairResult:
    mesh: MeshData
    status: str
    backend: str
    before: dict[str, Any]
    after: dict[str, Any]
    events: list[dict[str, Any]]
    review_reasons: list[str]
    policy: RepairPolicy
    face_changes: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return deepcopy(
            {
                "schema_version": "1.0",
                "status": self.status,
                "backend": self.backend,
                "before": self.before,
                "after": self.after,
                "face_changes": self.face_changes,
                "events": self.events,
                "review_reasons": self.review_reasons,
                "policy": self.policy.to_dict(),
                "output_fingerprint": self.mesh.fingerprint(),
            }
        )
