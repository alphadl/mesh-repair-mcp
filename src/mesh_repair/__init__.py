"""Migration adapter for the common in-memory NumPy session API."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field
import tempfile

import numpy as np

from agentic_mesh.geometry import Surface
from agentic_mesh.workspace import Workspace


class MeshData:
    def __init__(self, vertices, faces, metadata=None):
        validated = Surface(vertices, faces)
        self.vertices = np.array(validated.points, dtype=np.float64)
        self.faces = np.array(validated.triangles, dtype=np.int64)
        if metadata is not None and type(metadata) is not dict:
            raise ValueError("MeshData.metadata must be a dictionary")
        self.metadata = deepcopy(metadata) if metadata is not None else {}


@dataclass(frozen=True)
class RepairPolicy:
    profile: str = "surface"

    @classmethod
    def for_profile(cls, profile):
        if profile != "surface":
            raise ValueError(
                "This migration adapter supports the surface profile. Keep advanced legacy workflows in their existing environment."
            )
        return cls()


@dataclass
class RepairResult:
    mesh: MeshData
    status: str
    before: dict
    after: dict
    review_reasons: list
    events: list = field(default_factory=list)

    def to_dict(self):
        return {
            key: getattr(self, key)
            for key in ("status", "before", "after", "review_reasons", "events")
        }


def _metrics(values):
    return {
        **values,
        "num_faces": values["triangles"],
        "num_vertices": values["vertices"],
        "non_manifold_edges": values["nonmanifold_edges"],
    }


class RepairSession:
    def __init__(self, mesh, backend="auto", policy=None):
        if backend not in {"numpy", "auto"} or (
            policy is not None and policy != RepairPolicy()
        ):
            raise ValueError(
                "Only portable surface repair is available through this adapter"
            )
        if mesh.metadata:
            raise ValueError(
                "Legacy metadata may describe attributes; use the original runtime or explicitly pass geometry only"
            )
        self._temp = tempfile.TemporaryDirectory()
        self._desk = Workspace(self._temp.name)
        self._session = self._desk.open(Surface(mesh.vertices, mesh.faces))
        self.events = []

    @property
    def mesh(self):
        value = self._desk.surface(self._session)
        return MeshData(value.points, value.triangles)

    def inspect(self):
        return _metrics(self._desk.inspect(self._session)["current"])

    def apply(self, operation, parameters=None):
        event = {"operation": operation, "status": "rejected"}
        try:
            action = {
                "clean": "clean",
                "orient": "orient",
                "remove_loose_geometry": "compact",
            }[operation]
            if parameters not in (None, {}) and not (
                action == "clean" and parameters == {"distance": 0}
            ):
                raise ValueError("Unsupported legacy parameters")
            proposal = self._desk.propose(self._session, action)
            if not proposal["admissible"]:
                self._desk.reject(self._session, proposal["candidate_id"])
                event["reasons"] = proposal["reasons"]
            else:
                self._desk.accept(self._session, proposal["candidate_id"])
                event["status"] = "accepted"
        except (KeyError, ValueError, TypeError) as exc:
            event["reasons"] = [str(exc)]
        self.events.append(deepcopy(event))
        return event

    def repair(self):
        self.apply("clean")
        self.apply("orient")
        return self.result()

    def result(self):
        value, state = self._desk.snapshot(self._session)
        status = state["status"]
        reasons = list(state["review_reasons"])
        if self.events and self.events[-1]["status"] != "accepted":
            status = "failed"
            reasons.append(
                "Last requested action was rejected; the previous geometry was retained."
            )
        return RepairResult(
            MeshData(value.points, value.triangles),
            status,
            _metrics(state["before"]),
            _metrics(state["current"]),
            reasons,
            deepcopy(self.events),
        )

    def close(self):
        """Release this in-memory adapter's private temporary workspace."""
        self._temp.cleanup()
