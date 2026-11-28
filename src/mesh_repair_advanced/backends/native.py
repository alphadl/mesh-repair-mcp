"""Optional exact/native geometry backend.

Importing this module does not import the private native extension. Availability
is checked only when constructing the backend. No atomic operation invokes the
legacy component filter or keeps only a largest component as a side effect.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import numpy as np

if TYPE_CHECKING:
    from ..models import MeshData


class NativeBackend:
    name = "native"
    supported_actions = (
        "clean",
        "orient",
        "fill_holes",
        "fix_self_intersections",
        "voxel_remesh",
        "union_components",
        "remove_nested_shells",
        "collapse_short_edges",
    )

    def __init__(self) -> None:
        from ..models import BackendUnavailable

        try:
            from pymeshutils import algorithm, detect
            from meshlib import mrmeshpy
            from . import native_ops
        except (ImportError, OSError) as exc:
            raise BackendUnavailable(
                "Native repair needs compatible pymeshutils and MeshLib builds. "
                "Use the numpy backend for basic repair or the blender backend "
                "inside Blender; native kernels are not emulated."
            ) from exc
        self.algorithm = algorithm
        self.detect = detect
        self.ops = native_ops

    def inspect(self, mesh: MeshData) -> dict[str, Any]:
        from .numpy_backend import NumpyBackend

        report = NumpyBackend().inspect(mesh)
        # Native TopoMesh is deliberately constructed without cleanup. Return
        # useful basic diagnostics first rather than sending dirty faces to a
        # native builder or pretending that a failed check found no crossings.
        if report["degenerate_faces"] or report["duplicate_faces"]:
            report["limitations"] = [
                "Native intersection inspection requires cleaning degenerate and duplicate faces first."
            ]
            return report
        try:
            topology = self.ops._make_topo_mesh(mesh.vertices, mesh.faces, "area", 1)
            info = topology.get_topo_info()
            self_intersection = bool(
                self.detect.is_self_intersected(
                    mesh.vertices, mesh.faces, num_threads=1
                )
            )
        except (ValueError, RuntimeError) as exc:
            report["limitations"] = [f"Native inspection could not complete: {exc}"]
            return report
        report.update(
            {
                "num_components": len(info.components_sizes),
                "boundary_edges": int(info.boundary_edges_num),
                "non_manifold_edges": int(info.non_manifold_edges_num),
                "non_manifold_vertices": int(info.non_manifold_vertices_num),
                "is_manifold": bool(
                    info.non_manifold_edges_num == 0
                    and info.non_manifold_vertices_num == 0
                ),
                "is_closed": bool(info.boundary_edges_num == 0),
                "is_orientable": bool(info.is_orientable),
                "self_intersection": self_intersection,
                "self_intersection_verified": True,
                "self_intersection_check": "pymeshutils.native",
                "limitations": [
                    "Native intersection detection is a kernel check, not a formal exact-kernel certificate. "
                    "Separate asset objects are not checked against one another."
                ],
            }
        )
        # winding_consistent is deliberately the combinatorial edge-winding
        # check above, not an alias of the existence of an orientation.
        return report

    @staticmethod
    def _arguments(parameters: dict[str, Any]) -> tuple[int, str]:
        threads = parameters.get("num_threads", 1)
        strategy = parameters.get("component_strategy", "area")
        if isinstance(threads, bool) or not isinstance(threads, int) or threads < 1:
            raise ValueError("num_threads must be a positive integer")
        if strategy not in {"area", "count"}:
            raise ValueError("component_strategy must be 'area' or 'count'")
        return threads, strategy

    @staticmethod
    def validate_parameters(operation: str, parameters: dict[str, Any] | None):
        """Reject cross-backend tuning that this kernel cannot honor."""
        from ..operations import validate_operation

        parameters = validate_operation(operation, parameters)
        if operation == "fill_holes" and parameters.get("max_edges", 0) != 0:
            raise ValueError(
                "Native fill_holes only supports max_edges=0 (all boundary loops); "
                "use Blender for a bounded hole size"
            )
        unsupported = {
            "fix_self_intersections": {"max_rounds", "iterations", "strength"},
            "voxel_remesh": {"voxel_size"},
        }.get(operation, set()).intersection(parameters)
        if unsupported:
            raise ValueError(
                f"Native {operation} cannot honor parameters {sorted(unsupported)}; "
                "select Blender for those controls or omit them"
            )
        return parameters

    def _component_arrays(self, mesh: MeshData, strategy: str, threads: int):
        topology = self.ops._make_topo_mesh(
            mesh.vertices, mesh.faces, strategy, threads
        )
        return list(topology.split_components(threshold=0, fix_orient=False))

    def _require_manifold_orientable(self, vertices, faces, strategy, threads):
        topology = self.ops._make_topo_mesh(vertices, faces, strategy, threads)
        info = topology.get_topo_info()
        if (
            info.non_manifold_edges_num
            or info.non_manifold_vertices_num
            or not info.is_orientable
        ):
            raise ValueError(
                "Operation requires a manifold, orientable input; diagnose and clean first"
            )
        return topology, info

    def apply(
        self, mesh: MeshData, operation: str, parameters: dict[str, Any] | None = None
    ) -> MeshData:
        from .numpy_backend import NumpyBackend

        parameters = self.validate_parameters(operation, parameters)
        if operation not in self.supported_actions:
            raise ValueError(f"Unsupported native operation: {operation}")
        threads, strategy = self._arguments(parameters)
        if operation in {"clean", "orient"}:
            return NumpyBackend().apply(mesh, operation, parameters)

        result = mesh.copy()
        vertices, faces = result.vertices, result.faces
        ops = self.ops
        if operation == "fill_holes":
            # Requiring manifold input avoids builder-level face loss. Hole
            # closing changes topology but does not remove unrelated shells.
            self._require_manifold_orientable(vertices, faces, strategy, threads)
            native_mesh = ops._meshlib_mesh_from_arrays(vertices, faces)
            if native_mesh.topology.numValidFaces() != len(faces):
                raise ValueError("MeshLib conversion removed faces; fill_holes refused")
            ops._fill_all_holes(native_mesh, keep_largest=False)
            vertices, faces = ops._arrays_from_meshlib(native_mesh)
        elif operation == "fix_self_intersections":
            self._require_manifold_orientable(vertices, faces, strategy, threads)
            native_mesh = ops._meshlib_mesh_from_arrays(vertices, faces)
            if native_mesh.topology.numValidFaces() != len(faces):
                raise ValueError(
                    "MeshLib conversion removed faces; self-intersection repair refused"
                )
            vertices, faces = ops._repair_self_intersections(
                vertices, faces, native_mesh, keep_largest=False
            )
        elif operation == "voxel_remesh":
            max_voxel_num = parameters.get("max_voxel_num", None)
            if max_voxel_num is not None and (
                isinstance(max_voxel_num, bool)
                or not isinstance(max_voxel_num, int)
                or max_voxel_num < 1
            ):
                raise ValueError("max_voxel_num must be a positive integer")
            components = []
            for cv, cf in self._component_arrays(result, strategy, threads):
                cv, cf, _ = ops._repair_component_robust(
                    cv,
                    cf,
                    strategy,
                    threads,
                    False,
                    None,
                    max_voxel_num=max_voxel_num,
                    keep_largest=False,
                )
                components.append((cv, cf))
            vertices, faces = ops._merge_components(components)
        elif operation == "union_components":
            components = []
            for cv, cf in self._component_arrays(result, strategy, threads):
                topology, info = self._require_manifold_orientable(
                    cv, cf, strategy, threads
                )
                if info.boundary_edges_num:
                    raise ValueError("Boolean union requires closed input components")
                if self.detect.is_self_intersected(cv, cf, num_threads=threads):
                    raise ValueError(
                        "Repair component self-intersections before Boolean union"
                    )
                cf = topology.get_oriented_faces()
                components.append((cv, cf))
            # No component cap, threshold filter, or nested-shell removal here.
            vertices, faces = ops._merge_components(
                ops._union_intersecting_components(components, threads)
            )
        elif operation == "remove_nested_shells":
            topology, info = self._require_manifold_orientable(
                vertices, faces, strategy, threads
            )
            if info.boundary_edges_num:
                raise ValueError("Nested-shell extraction requires closed shells")
            vertices, faces = topology.extract_outer_components()
        elif operation == "collapse_short_edges":
            threshold = parameters.get("length_threshold", 1e-6)
            if (
                isinstance(threshold, bool)
                or not isinstance(threshold, (int, float))
                or not np.isfinite(threshold)
                or threshold < 0
            ):
                raise ValueError(
                    "length_threshold must be a finite non-negative length in input units"
                )
            vertices, faces, cleared = self.algorithm.collapse_short_edges(
                vertices, faces, len_threshold=float(threshold)
            )
            result.metadata["short_edges_cleared"] = bool(cleared)
        ops._require_non_empty_mesh(vertices, faces, operation)
        result.vertices = np.ascontiguousarray(vertices, dtype=np.float64)
        result.faces = np.ascontiguousarray(faces, dtype=np.int64)
        result.metadata["topology_preserved"] = bool(
            len(result.vertices) == len(mesh.vertices)
            and np.array_equal(result.faces, mesh.faces)
        )
        return result
