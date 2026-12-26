"""Constrained repair sessions with real reinspection, rollback and replay checkpoints."""

from __future__ import annotations
from copy import deepcopy
from pathlib import Path
import json
import time
import numpy as np
from .models import MeshData, RepairPolicy, RepairResult
from .operations import OPERATIONS, operation_specs, validate_operation
from .backends import get_backend
from .cleanup import check_surface, cleanup_operations


def _json_argument(value):
    try:
        json.dumps(value, allow_nan=False)
        return deepcopy(value)
    except (TypeError, ValueError, OverflowError, RecursionError):
        return {"invalid_argument": "non-JSON or non-finite input"}


def _face_prefix(source, candidate, operation, preserved):
    """Trace original IDs across verified index edits and append-only hole fills."""
    if not source.metadata.get("face_prefix_preserved", True):
        return False
    if preserved:
        return True
    return bool(
        operation in ("fill_holes", "fill_patch")
        and len(candidate.vertices) >= len(source.vertices)
        and len(candidate.faces) > len(source.faces)
        and np.array_equal(source.faces, candidate.faces[:len(source.faces)])
    )


def _shape_change(reference, candidate):
    from .backends.numpy_backend import _valid_faces

    def surface_vertices(mesh):
        valid = _valid_faces(mesh)
        return mesh.vertices[
            np.unique(mesh.faces[valid] if valid.any() else mesh.faces)
        ]

    reference_points = surface_vertices(reference)
    candidate_points = surface_vertices(candidate)
    scale = float(np.linalg.norm(np.ptp(reference_points, axis=0)))
    same_indices = (
        candidate.metadata.get("topology_preserved") is True
        and len(reference.vertices) == len(candidate.vertices)
        and np.array_equal(
            np.sort(reference.faces, axis=1), np.sort(candidate.faces, axis=1)
        )
    )
    if same_indices:
        distances = np.linalg.norm(reference.vertices - candidate.vertices, axis=1)
        method = "corresponding_vertices"
        sampled = False
    else:
        # Refinement adds vertices on an unchanged surface. Vertex nearest-
        # neighbor distances would falsely reject these exact subdivisions.
        from .verification import _surface_deviation

        measured = _surface_deviation(candidate, reference, 128, 2_000_000)
        maximum = measured["max_distance"]
        exact = measured["coverage"] == "exact_oriented_triangles"
        valid = maximum is not None and (
            exact or all(row["samples_tested"] > 0 for row in measured["directions"])
        )
        return {
            "method": measured["method"] if exact else "sampled_symmetric_surface_distance",
            "sampled": not exact,
            "measurement_valid": valid,
            "max_distance": maximum,
            "p95_distance": measured["p95_distance"],
            "max_distance_ratio": maximum / max(scale, np.finfo(float).tiny)
            if valid
            else None,
            "reference": "initial_input",
            "coordinate_units": reference.metadata.get("units", "input_units"),
            "coverage": measured["coverage"],
            "directions": measured["directions"],
            "limitations": measured["limitations"],
        }
    maximum = float(distances.max(initial=0))
    return {
        "method": method,
        "sampled": sampled,
        "max_distance": maximum,
        "p95_distance": float(np.quantile(distances, 0.95)),
        "max_distance_ratio": maximum / max(scale, np.finfo(float).tiny),
        "reference": "initial_input",
        "coordinate_units": reference.metadata.get("units", "input_units"),
    }


class RepairSession:
    """Each action operates on a copy and commits only after validation.

    This API is in-process. Use JSONL/CLI subprocess workers or the existing
    FaaS worker when crash/timeout isolation of native kernels is required.
    """

    def __init__(
        self, mesh: MeshData, backend="auto", policy=None, checkpoint_dir=None
    ):
        if not isinstance(mesh, MeshData):
            raise TypeError("mesh must be MeshData")
        self.policy = policy or RepairPolicy()
        if not isinstance(self.policy, RepairPolicy):
            raise TypeError("policy must be RepairPolicy")
        self._check_size(mesh)
        if self.policy.protected_vertices and max(
            self.policy.protected_vertices
        ) >= len(mesh.vertices):
            raise ValueError("protected vertex index is outside the original mesh")
        self.backend = get_backend(backend)
        self._original = mesh.copy()
        self._mesh = mesh.copy()
        if self.policy.geometry_only:
            self._mesh.metadata["geometry_only"] = True
        self.events = []
        self._steps = 0
        self._shape_unverified = False
        self.checkpoint_dir = (
            Path(checkpoint_dir).expanduser().resolve() if checkpoint_dir else None
        )
        self._before = self._inspect(self._mesh)
        self._after = deepcopy(self._before)
        self._checkpoint(self._mesh)

    @property
    def mesh(self):
        return self._mesh.copy()

    def _check_size(self, mesh):
        if (
            len(mesh.vertices) > self.policy.max_vertices
            or len(mesh.faces) > self.policy.max_faces
        ):
            raise ValueError("mesh exceeds policy vertex/face resource limits")

    def _inspect(self, mesh):
        report = self.backend.inspect(mesh.copy())
        if not isinstance(report, dict):
            raise ValueError("backend diagnostics must be an object")
        json.dumps(report, allow_nan=False)
        return deepcopy(report)

    def inspect(self):
        return deepcopy(self._after)

    def state(self):
        """Serializable continuation state; geometry is stored separately as NPZ."""
        return {
            "schema_version": "1.0",
            "backend": self.backend.name,
            "policy": self.policy.to_dict(),
            "steps": self._steps,
            "events": deepcopy(self.events),
            "shape_unverified": self._shape_unverified,
            "original_fingerprint": self._original.fingerprint(),
            "current_fingerprint": self._mesh.fingerprint(),
        }

    @classmethod
    def from_state(cls, original, mesh, state, *, checkpoint_dir=None):
        if not isinstance(state, dict) or state.get("schema_version") != "1.0":
            raise ValueError("unsupported repair continuation state")
        if original.fingerprint() != state.get(
            "original_fingerprint"
        ) or mesh.fingerprint() != state.get("current_fingerprint"):
            raise ValueError(
                "checkpoint geometry fingerprint does not match continuation state"
            )
        steps = state.get("steps")
        events = state.get("events")
        if (
            type(steps) is not int
            or steps < 0
            or not isinstance(events, list)
            or len(events) > 1000
        ):
            raise ValueError("invalid continuation history")
        json.dumps(state, allow_nan=False)
        session = cls(
            original,
            backend=state["backend"],
            policy=RepairPolicy(**state["policy"]),
            checkpoint_dir=checkpoint_dir,
        )
        session._mesh = mesh.copy()
        session._after = session._inspect(session._mesh)
        session._steps = steps
        session.events = deepcopy(events)
        session._shape_unverified = bool(state.get("shape_unverified", False))
        return session

    def capabilities(self):
        actual = operation_specs(self.backend)
        return {
            "backend": self.backend.name,
            "policy": self.policy.to_dict(),
            "operations": [
                {
                    "name": name,
                    "description": spec["description"],
                    "supported": name in self.backend.supported_actions,
                    "permitted": (
                        spec["permission"] is None
                        or getattr(self.policy, spec["permission"])
                    )
                    and all(
                        getattr(self.policy, p)
                        for p in spec.get("additional_permissions", [])
                    ),
                    "permission": spec["permission"],
                    "additional_permissions": list(
                        spec.get("additional_permissions", [])
                    ),
                    "parameters": actual.get(name, {}).get("parameters", {}),
                }
                for name, spec in OPERATIONS.items()
            ],
        }

    def _checkpoint(self, mesh):
        if self.checkpoint_dir is None:
            return None
        self.checkpoint_dir.mkdir(parents=True, exist_ok=True)
        path = self.checkpoint_dir / (mesh.fingerprint() + ".npz")
        if not path.exists():
            # Exclusive create prevents clobbering an existing replay state.
            with path.open("xb") as stream:
                np.savez_compressed(
                    stream,
                    vertices=mesh.vertices,
                    faces=mesh.faces,
                    metadata_json=json.dumps(mesh.metadata, allow_nan=False),
                )
        return str(path)

    def _regressions(
        self, before, after, candidate, operation, *, allow_added_surface=False
    ):
        problems = []
        for key in (
            "non_manifold_edges",
            "non_manifold_vertices",
            "degenerate_faces",
            "duplicate_faces",
            "self_intersection_candidates",
        ):
            if key in before and key in after and after[key] > before[key]:
                problems.append(f"{key} increased")
        if (
            before.get("self_intersection") is False
            and after.get("self_intersection") is True
        ):
            problems.append("introduced self-intersections")
        allow_split = (
            operation == "repair_non_manifold"
            and self.policy.allow_topology_change
            and not self.policy.require_closed
            and before.get("is_manifold") is False
        )
        if (
            before.get("is_closed") is True
            and after.get("is_closed") is False
            and not allow_split
        ):
            problems.append("opened a previously closed mesh")
        if (
            not self.policy.allow_component_removal
            and not (
                operation
                in ("union_components", "bridge_boundaries", "stitch_boundaries")
                and self.policy.allow_union
            )
            and after.get("num_components", 0) < before.get("num_components", 0)
        ):
            problems.append("component count decreased without permission")
        if (
            len(candidate.faces)
            > len(self._original.faces) * self.policy.max_faces_ratio
        ):
            problems.append("face growth exceeds policy limit")
        shape = _shape_change(self._original, candidate)
        # An authorized cap adds a surface that was absent in the broken input.
        # This is not vertex displacement. Prove that every original vertex is
        # unchanged and every original triangle survives before exempting only
        # that explicit additive case from the displacement gate. The measured
        # surface difference is retained verbatim for independent review.
        if allow_added_surface and np.array_equal(
            candidate.vertices, self._original.vertices
        ):
            old = np.ascontiguousarray(np.sort(self._original.faces, axis=1))
            new = np.ascontiguousarray(np.sort(candidate.faces, axis=1))
            row_type = np.dtype((np.void, old.dtype.itemsize * 3))
            if (
                len(new) > len(old)
                and np.isin(
                    old.view(row_type).ravel(), new.view(row_type).ravel()
                ).all()
            ):
                shape["authorized_additive_patch"] = True
                shape["existing_vertices_unchanged"] = True
                shape["displacement_limit_scope"] = (
                    "Unchanged existing vertices; explicitly authorized new faces are measured but exempt from displacement rejection."
                )
        if self.policy.protected_vertices:
            if candidate.metadata.get("topology_preserved") is not True:
                problems.append("protected vertices require preserved source indexing")
            elif not np.array_equal(
                candidate.vertices[list(self.policy.protected_vertices)],
                self._original.vertices[list(self.policy.protected_vertices)],
            ):
                problems.append("protected vertices moved")
        if (
            shape.get("measurement_valid", True) is not True
            or shape["max_distance_ratio"] is None
        ):
            problems.append(
                "shape preservation could not be measured bidirectionally within the surface-test budget"
            )
        elif shape[
            "max_distance_ratio"
        ] > self.policy.max_displacement_ratio and not shape.get(
            "authorized_additive_patch", False
        ):
            problems.append("shape change exceeds policy displacement ratio")
        return problems, shape

    def apply(self, operation, parameters=None):
        started = time.perf_counter()
        before = deepcopy(self._after)
        event = {
            "step": len(self.events) + 1,
            "operation": operation
            if isinstance(operation, str)
            else "<invalid operation>",
            "parameters": _json_argument(parameters if parameters is not None else {}),
            "schema_version": "1.0",
            "policy": self.policy.to_dict(),
            "backend": self.backend.name,
            "input_fingerprint": self._mesh.fingerprint(),
            "before": before,
            "status": "rejected",
        }
        try:
            parameters = validate_operation(operation, parameters)
            event["parameters"] = parameters
            if self._steps >= self.policy.max_steps:
                raise ValueError("repair action budget exhausted")
            self._steps += 1
            if operation not in self.backend.supported_actions:
                raise ValueError(
                    f"{operation} is unavailable on {self.backend.name}; inspect capabilities"
                )
            permission = OPERATIONS[operation]["permission"]
            if permission and not getattr(self.policy, permission):
                raise ValueError(f"{operation} requires policy.{permission}=True")
            self._additional_permissions(operation)
            incoming = self._mesh.copy()
            incoming.metadata.pop("topology_preserved", None)
            candidate = self.backend.apply(incoming, operation, parameters)
            if not isinstance(candidate, MeshData):
                raise ValueError("backend did not return MeshData")
            candidate = MeshData(
                candidate.vertices, candidate.faces, candidate.metadata
            )
            current_preserved = (
                candidate.metadata.get("topology_preserved") is True
                or candidate.fingerprint() == self._mesh.fingerprint()
            )
            candidate.metadata["face_prefix_preserved"] = _face_prefix(
                self._mesh, candidate, operation, current_preserved
            )
            candidate.metadata["operation_topology_preserved"] = current_preserved
            candidate.metadata["topology_preserved"] = bool(
                self._mesh.metadata.get("topology_preserved", True)
                and self._mesh.metadata.get("source_topology_preserved", True)
                and current_preserved
            )
            candidate.metadata["source_topology_preserved"] = candidate.metadata[
                "topology_preserved"
            ]
            self._check_size(candidate)
            after = self._inspect(candidate)
            reasons, shape = self._regressions(
                before,
                after,
                candidate,
                operation,
                allow_added_surface=self.policy.allow_fill_holes
                and operation in ("fill_holes", "fill_patch"),
            )
            event.update(
                {
                    "candidate_fingerprint": candidate.fingerprint(),
                    "after": after,
                    "shape_change": shape,
                }
            )
            if reasons:
                event["reasons"] = reasons
            else:
                checkpoint = self._checkpoint(candidate)
                self._mesh = candidate
                self._after = after
                # A topology-changing sampled displacement proxy needs review.
                if (
                    shape["sampled"]
                    and candidate.fingerprint() != event["input_fingerprint"]
                ):
                    self._shape_unverified = True
                event.update(
                    {
                        "status": "accepted",
                        "changed": candidate.fingerprint()
                        != event["input_fingerprint"],
                        "output_fingerprint": candidate.fingerprint(),
                        "checkpoint": checkpoint,
                        "backend_details": deepcopy(
                            candidate.metadata.get("blender_operation", {})
                        ),
                    }
                )
        except ValueError as exc:
            event["reasons"] = [str(exc)]
        except Exception as exc:
            event.update(
                {
                    "status": "error",
                    "error_type": type(exc).__name__,
                    "reasons": [str(exc)],
                }
            )
        event["elapsed_ms"] = round((time.perf_counter() - started) * 1000, 3)
        self.events.append(deepcopy(event))
        if self.checkpoint_dir:
            with (self.checkpoint_dir / "trajectory.jsonl").open(
                "a", encoding="utf-8"
            ) as stream:
                stream.write(json.dumps(event, allow_nan=False) + "\n")
        return deepcopy(event)

    def _additional_permissions(self, operation):
        for permission in OPERATIONS[operation].get("additional_permissions", []):
            if not getattr(self.policy, permission):
                raise ValueError(f"{operation} requires policy.{permission}=True")

    def apply_batch(self, operations):
        """Execute a bounded geometry transaction, validating its final state.

        Temporary topology regressions stay private. Permissions, finite arrays,
        resource limits and protected vertices remain enforced at every step.
        All requested child actions consume budget even if a later child fails.
        There is one public event and one commit, or the input is retained.
        """
        started = time.perf_counter()
        before = deepcopy(self._after)
        event = {
            "step": len(self.events) + 1,
            "operation": "batch",
            "parameters": _json_argument(operations),
            "schema_version": "1.0",
            "policy": self.policy.to_dict(),
            "backend": self.backend.name,
            "input_fingerprint": self._mesh.fingerprint(),
            "before": before,
            "status": "rejected",
            "transaction": True,
            "children": [],
            "committed": False,
        }
        try:
            if not isinstance(operations, list) or not 1 <= len(operations) <= 100:
                raise ValueError("batch requires 1..100 operation objects")
            validated = []
            for item in operations:
                if (
                    not isinstance(item, dict)
                    or set(item) - {"operation", "parameters", "region"}
                    or "operation" not in item
                ):
                    raise ValueError(
                        "each batch item requires operation and optional parameters/region"
                    )
                params = deepcopy(item.get("parameters", {}))
                if not isinstance(params, dict):
                    raise ValueError("batch parameters must be an object")
                if "region" in item:
                    if "region" in params:
                        raise ValueError("provide each region once")
                    params["region"] = deepcopy(item["region"])
                name = item["operation"]
                params = validate_operation(name, params)
                if name not in self.backend.supported_actions:
                    raise ValueError(f"{name} unavailable on {self.backend.name}")
                permission = OPERATIONS[name]["permission"]
                if permission and not getattr(self.policy, permission):
                    raise ValueError(f"{name} requires policy.{permission}=True")
                self._additional_permissions(name)
                validated.append((name, params))
            if self._steps + len(validated) > self.policy.max_steps:
                raise ValueError("batch exceeds remaining repair action budget")
            self._steps += len(validated)
            event["reserved_steps"] = len(validated)
            candidate = self._mesh.copy()
            previous_diagnostics = before
            authorized_merge_loss = 0
            for index, (name, params) in enumerate(validated):
                child_started = time.perf_counter()
                incoming = candidate.copy()
                incoming.metadata.pop("topology_preserved", None)
                child = {
                    "index": index,
                    "operation": name,
                    "parameters": params,
                    "input_fingerprint": candidate.fingerprint(),
                }
                event["children"].append(child)
                try:
                    output = self.backend.apply(incoming, name, params)
                    if not isinstance(output, MeshData):
                        raise ValueError("backend did not return MeshData")
                    output = MeshData(output.vertices, output.faces, output.metadata)
                    preserved = (
                        output.metadata.get("topology_preserved") is True
                        or output.fingerprint() == candidate.fingerprint()
                    )
                    output.metadata["face_prefix_preserved"] = _face_prefix(
                        candidate, output, name, preserved
                    )
                    output.metadata["operation_topology_preserved"] = preserved
                    output.metadata["topology_preserved"] = bool(
                        candidate.metadata.get("topology_preserved", True)
                        and candidate.metadata.get("source_topology_preserved", True)
                        and preserved
                    )
                    output.metadata["source_topology_preserved"] = output.metadata[
                        "topology_preserved"
                    ]
                    self._check_size(output)
                    if (
                        len(output.faces)
                        > len(self._original.faces) * self.policy.max_faces_ratio
                    ):
                        raise ValueError(
                            "intermediate face growth exceeds policy limit"
                        )
                    if self.policy.protected_vertices:
                        if not output.metadata["topology_preserved"]:
                            raise ValueError(
                                "protected vertices require preserved source indexing"
                            )
                        protected = list(self.policy.protected_vertices)
                        if not np.array_equal(
                            output.vertices[protected],
                            self._original.vertices[protected],
                        ):
                            raise ValueError(
                                "protected vertices moved in an intermediate state"
                            )
                    diagnostics = self._inspect(output)
                    loss = previous_diagnostics.get(
                        "num_components", 0
                    ) - diagnostics.get("num_components", 0)
                    if loss > 0 and not self.policy.allow_component_removal:
                        if (
                            name
                            in (
                                "union_components",
                                "bridge_boundaries",
                                "stitch_boundaries",
                            )
                            and self.policy.allow_union
                        ):
                            authorized_merge_loss += loss
                        else:
                            raise ValueError(
                                "intermediate component loss requires explicit removal or merge permission"
                            )
                    candidate = output
                    previous_diagnostics = diagnostics
                    child.update(
                        {
                            "status": "executed_private",
                            "output_fingerprint": candidate.fingerprint(),
                            "diagnostics": diagnostics,
                            "backend_details": deepcopy(
                                candidate.metadata.get("blender_operation", {})
                            ),
                        }
                    )
                except Exception as exc:
                    child.update(
                        {
                            "status": "error",
                            "error_type": type(exc).__name__,
                            "reason": str(exc),
                        }
                    )
                    raise
                finally:
                    child["elapsed_ms"] = round(
                        (time.perf_counter() - child_started) * 1000, 3
                    )
            after = self._inspect(candidate)
            union_allowed = (
                self.policy.allow_union
                and authorized_merge_loss > 0
                and before.get("num_components", 0) - after.get("num_components", 0)
                <= authorized_merge_loss
            )
            reasons, shape = self._regressions(
                before,
                after,
                candidate,
                "union_components" if union_allowed else "batch",
                allow_added_surface=self.policy.allow_fill_holes
                and any(name in ("fill_holes", "fill_patch") for name, _ in validated),
            )
            event.update(
                {
                    "candidate_fingerprint": candidate.fingerprint(),
                    "after": after,
                    "shape_change": shape,
                }
            )
            if reasons:
                event["reasons"] = reasons
            else:
                # Only the first, unparameterized NumPy cleanup can substitute
                # an exact proof for the generic sampled-distance review.
                if (
                    not self.events
                    and self.backend.name == "numpy"
                    and operations == cleanup_operations()
                ):
                    try:
                        check_surface(self._original, candidate)
                    except ValueError as exc:
                        shape["exact_indexed_surface"] = False
                        shape["surface_error"] = str(exc)
                    else:
                        shape["exact_indexed_surface"] = True
                checkpoint = self._checkpoint(candidate)
                self._mesh = candidate
                self._after = after
                if shape.get("exact_indexed_surface") is False or (
                    shape.get("exact_indexed_surface") is None
                    and shape["sampled"]
                    and candidate.fingerprint() != event["input_fingerprint"]
                ):
                    self._shape_unverified = True
                event.update(
                    {
                        "status": "accepted",
                        "committed": True,
                        "changed": candidate.fingerprint()
                        != event["input_fingerprint"],
                        "output_fingerprint": candidate.fingerprint(),
                        "checkpoint": checkpoint,
                    }
                )
        except ValueError as exc:
            event["reasons"] = [str(exc)]
        except Exception as exc:
            event.update(
                {
                    "status": "error",
                    "error_type": type(exc).__name__,
                    "reasons": [str(exc)],
                }
            )
        event["elapsed_ms"] = round((time.perf_counter() - started) * 1000, 3)
        self.events.append(deepcopy(event))
        if self.checkpoint_dir:
            with (self.checkpoint_dir / "trajectory.jsonl").open(
                "a", encoding="utf8"
            ) as stream:
                stream.write(json.dumps(event, allow_nan=False) + "\n")
        return deepcopy(event)

    def repair(self):
        """A bounded baseline policy; agents may instead select explicit actions."""
        dirty = any(
            self._after.get(k, 0)
            for k in (
                "duplicate_vertices",
                "unused_vertices",
                "degenerate_faces",
                "duplicate_faces",
            )
        )
        if dirty:
            self.apply("clean")
        if "orient" in self.backend.supported_actions:
            self.apply("orient")
        if (
            self.policy.allow_fill_holes
            and self._after.get("boundary_edges", 0) > 0
            and "fill_holes" in self.backend.supported_actions
        ):
            self.apply("fill_holes")
        if (
            self._after.get("self_intersection") is True
            and "fix_self_intersections" in self.backend.supported_actions
        ):
            self.apply("fix_self_intersections")
        topology_bad = (
            self._after.get("is_manifold") is False
            or self._after.get("is_orientable") is False
            or self.policy.require_closed
            and self._after.get("is_closed") is False
            or self._after.get("self_intersection") is True
        )
        if (
            topology_bad
            and self.policy.allow_voxel_remesh
            and "voxel_remesh" in self.backend.supported_actions
        ):
            if self.backend.name == "blender":
                diagonal = float(np.linalg.norm(np.ptp(self._mesh.vertices, axis=0)))
                parameters = {"voxel_size": diagonal / 256}
            else:
                parameters = {}
            self.apply("voxel_remesh", parameters)
        # Fusion and shell deletion are explicit agent actions, never guessed.
        return self.result()

    def review_status(
        self, *, independent_intersection_pass=False
    ) -> tuple[str, list[str]]:
        """Read the current review decision without copying the mesh arrays."""
        reasons = []
        after = self._after
        for key in (
            "degenerate_faces",
            "duplicate_faces",
            "non_manifold_edges",
            "non_manifold_vertices",
        ):
            if after.get(key, 0):
                reasons.append(f"remaining {key}: {after[key]}")
        if after.get("is_manifold") is not True:
            reasons.append("manifoldness not satisfied")
        if after.get("is_orientable") is not True:
            reasons.append("orientability not satisfied or unverified")
        if after.get("winding_consistent") is not True:
            reasons.append("face winding is inconsistent or unverified")
        if after.get("inward_components", 0):
            reasons.append(
                "closed shells have inward winding; confirm cavity intent"
                if after.get("num_components", 0) > 1
                else "closed components face inward"
            )
        if self.policy.require_closed and after.get("is_closed") is not True:
            reasons.append("task requires closed geometry")
        if after.get("self_intersection") is True:
            reasons.append("self-intersections remain")
        if not independent_intersection_pass and (
            after.get("self_intersection") is None
            or after.get("self_intersection_verified") is not True
        ):
            reasons.append(
                "self-intersection check is unavailable or has limited coverage"
            )
        elif (not independent_intersection_pass and self.backend.name == "numpy"
              and after.get("self_intersection") is False):
            reasons.append("Run independent mesh_verify before delivery. Inspection is a bounded screen.")
        if self._shape_unverified:
            initial = self.events[0].get("shape_change", {}) if self.events else {}
            reasons.append(
                initial.get("surface_error")
                or "shape preservation uses a sampled surface-distance check; inspect appearance"
            )
        failed_last_action = bool(
            self.events and self.events[-1]["status"] in ("error", "rejected")
        )
        if failed_last_action:
            reasons.append(
                "last requested action failed or was rejected; previous accepted mesh retained"
            )
        status = (
            "failed" if failed_last_action else "needs_review" if reasons else "ready"
        )
        return status, reasons

    def face_changes(self, *, offset=0):
        """Page through edits from the opened geometry to the current snapshot."""
        from .face_changes import compare_faces

        return compare_faces(self._original, self._mesh, offset=offset)

    def result(self):
        status, reasons = self.review_status()
        return RepairResult(
            self._mesh.copy(),
            status,
            self.backend.name,
            deepcopy(self._before),
            deepcopy(self._after),
            deepcopy(self.events),
            reasons,
            self.policy,
            self.face_changes(),
        )
