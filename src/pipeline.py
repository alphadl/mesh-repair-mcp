"""Core triangle-mesh repair pipeline.

Compatibility entry point for the five-stage native repair workflow. Install
compatible pymeshutils and MeshLib builds before executing a repair.
"""

from __future__ import annotations
import logging
import time
from typing import Any, Dict, List, Optional, Tuple
import numpy as np
from numpy.typing import NDArray
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pymeshutils import detect

from mesh_repair_advanced.backends.native import NativeBackend
import algorithm_config as config

LOGGER = logging.getLogger(__name__)
LOGGER.setLevel(logging.INFO)

FloatArray = NDArray[np.floating]
IntArray = NDArray[np.integer]
MeshArrays = Tuple[FloatArray, IntArray]
MeshBounds = Tuple[FloatArray, FloatArray]
MeshArraysWithOrientInfo = Tuple[
    FloatArray, IntArray, bool, Optional["detect.TopoMesh"]
]
PipelineResult = Tuple[FloatArray, IntArray, Dict[str, bool]]


from mesh_repair_advanced.backends.native_ops import (
    _elapsed_ms,
    _make_topo_mesh,
    _topology_is_healthy,
    _select_components,
    _component_voxel_limits,
    _repair_component_default,
    _repair_component_robust,
    _orient_repaired_mesh,
    _keep_largest_meshlib_component,
    _meshlib_mesh_from_arrays,
    _fill_all_holes,
    _limited_offset_voxel_size,
    _repair_self_intersections,
    _arrays_from_meshlib,
    _inspect_component_output,
    _healthy_component_inspection,
    _component_needs_robust_fallback,
    _component_intersection_sets,
    _UnionComponent,
    _union_component_pair,
    _union_intersecting_components,
    _bounds_intersect,
    _merge_components,
    _require_non_empty_mesh,
    _validate_pipeline_inputs,
)


def pipeline(
    v_data: FloatArray,
    f_data: IntArray,
    repair_method: str = "auto",
    split_components: bool = True,
    component_strategy: str = "area",
    component_threshold: float = 0.001,
    fix_self_intersection: bool = True,
    num_threads: int = 1,
    remove_nested_components: bool = True,
) -> PipelineResult:
    """Repair a triangle mesh and report the topology of the result.

    ``v_data`` and ``f_data`` can be read-only shared-memory views.  This
    function never mutates them.  With ``split_components=False`` only the
    largest component (according to ``component_strategy``) is retained.
    Otherwise components smaller than ``component_threshold`` times the
    whole mesh metric are discarded only if their topology is unhealthy.
    At most ``MAX_COMPONENT_NUM`` components survive, in metric order.
    Robust voxel budgets scale linearly with each retained component's AABB
    diagonal relative to the longest one, with a ``MIN_VOXEL_NUM`` floor.

    ``repair_method="auto"`` tries the default repair path first and inspects
    its output.  It falls back once to robust voxel repair for topology defects,
    and also for a remaining self-intersection when self-intersection repair is
    enabled. Robust repair output is inspected rather than assumed successful.
    The merged result is checked for self-intersections and oriented by shell
    nesting. Face-intersecting components are united with exact-kernel booleans.
    Nested shells are removed by default; set remove_nested_components=False
    to retain them.

    ``remove_nested_components=True`` extracts all outermost shells after
    repair and union, removing cavity walls and any solids nested inside them.
    Separate exterior components and through-holes are preserved. Extraction
    is attempted directly; the final inspection describes the extracted mesh.
    """
    _validate_pipeline_inputs(
        v_data=v_data,
        f_data=f_data,
        repair_method=repair_method,
        split_components=split_components,
        component_strategy=component_strategy,
        component_threshold=component_threshold,
        fix_self_intersection=fix_self_intersection,
        num_threads=num_threads,
        remove_nested_components=remove_nested_components,
    )

    native = NativeBackend()
    algorithm, detect = native.algorithm, native.detect
    pipeline_started = time.perf_counter()
    LOGGER.info(
        f"pipeline started: vertices={len(v_data)}, faces={len(f_data)}, repair_method={repair_method}, split_components={split_components}, "
        f"component_strategy={component_strategy}, component_threshold={float(component_threshold):.6g}, fix_self_intersection={fix_self_intersection}, "
        f"remove_nested_components={remove_nested_components}, short_edge_threshold={config.SHORT_EDGE_THRESHOLD}, num_threads={num_threads}"
    )

    # Stage 1: clean invalid geometry and select the components to process.
    stage_started = time.perf_counter()
    try:
        vertices, _, faces = algorithm.unique_vertices_3d(
            v_data, f_data, num_threads=num_threads
        )
    except ValueError:
        faces = detect.remove_invalid_and_duplicate_faces(
            v_data, f_data, num_threads=num_threads
        )
        vertices, _, faces = algorithm.unique_vertices_3d(
            v_data, faces, num_threads=num_threads
        )
    except Exception as e:
        raise e
    vertices, faces = algorithm.remove_degenerate_faces(
        np.ascontiguousarray(vertices, dtype=np.float64),
        np.ascontiguousarray(faces, dtype=np.int32),
        remove_invalid_and_duplicate_faces=True,
        num_threads=num_threads,
    )
    _require_non_empty_mesh(vertices, faces, "basic cleanup")
    # remove_degenerate_faces can reorder otherwise unchanged vertices and
    # faces.  Only an actual removal changes the logical input mesh.
    mesh_changed = len(vertices) != len(v_data) or len(faces) != len(f_data)

    whole_mesh = _make_topo_mesh(vertices, faces, component_strategy, num_threads)
    whole_info = whole_mesh.get_topo_info()
    topology_was_healthy = _topology_is_healthy(whole_info)
    component_count = len(whole_info.components_sizes)
    absolute_threshold: Optional[float] = None
    selection_mode = "single"

    if component_count == 1:
        if whole_info.is_orientable:
            oriented_faces = whole_mesh.get_oriented_faces()
            mesh_changed = mesh_changed or not np.array_equal(oriented_faces, faces)
            components = [(vertices, oriented_faces, True, whole_mesh)]
        else:
            components = [(vertices, faces, False, whole_mesh)]
    elif not split_components:
        mesh_changed = True
        vertices, faces = whole_mesh.extract_max_component(
            fix_orient=whole_info.is_orientable
        )
        components = [(vertices, faces, whole_info.is_orientable, None)]
        selection_mode = "largest-only"
    else:
        mesh_changed = True
        selection_mode = "split-and-filter"
        if component_strategy == "area":
            absolute_threshold = float(component_threshold) * float(
                whole_mesh.get_total_area()
            )
        else:
            absolute_threshold = int(
                np.ceil(float(component_threshold) * int(whole_info.faces_num))
            )
        components = _select_components(
            whole_mesh, absolute_threshold, component_strategy, num_threads
        )
        component_count = len(components)
    whole_mesh = None

    if len(components) == 0:
        raise ValueError("component filtering removed every mesh component")

    absolute_threshold_log = (
        "n/a" if absolute_threshold is None else f"{absolute_threshold:.6g}"
    )
    LOGGER.info(
        f"stage 1 complete: cleaned_vertices={len(vertices)}, cleaned_faces={len(faces)}, selected_components={component_count}, "
        f"selection={selection_mode}, absolute_threshold={absolute_threshold_log}, "
        f"manifold={whole_info.non_manifold_edges_num == 0 and whole_info.non_manifold_vertices_num == 0}, "
        f"closed={whole_info.boundary_edges_num == 0}, orientable={bool(whole_info.is_orientable)}, elapsed_ms={_elapsed_ms(stage_started):.3f}"
    )
    component_voxel_limits = _component_voxel_limits(components)
    repaired: List[MeshArrays] = []

    # Stages 2 and 3: repair topology, then optionally repair self-intersection.
    repair_stage_started = time.perf_counter()
    for component_index, (
        component_vertices,
        component_faces,
        component_oriented,
        cached_component_topomesh,
    ) in enumerate(components, start=1):
        components[component_index - 1] = None
        component_started = time.perf_counter()
        meshlib_mesh: Optional[Any] = None
        LOGGER.info(
            f"component {component_index}/{len(components)} started: "
            f"vertices={len(component_vertices)}, faces={len(component_faces)}"
        )

        pre_repair_self_intersected: Optional[bool] = None
        max_voxel_num = component_voxel_limits[component_index - 1]
        component_topology_healthy = (
            _topology_is_healthy(cached_component_topomesh.get_topo_info())
            if cached_component_topomesh is not None
            else topology_was_healthy
        )
        repair_required = not component_topology_healthy
        if repair_method == "robust" and not repair_required:
            pre_repair_self_intersected = bool(
                detect.is_self_intersected(
                    component_vertices, component_faces, num_threads=num_threads
                )
            )
            repair_required = pre_repair_self_intersected
            LOGGER.info(
                f"component {component_index}/{len(components)} robust repair "
                f"pre-check: topology_healthy=True, self_intersected={pre_repair_self_intersected}"
            )

        if repair_required:
            mesh_changed = True
            LOGGER.info(
                f"component {component_index}/{len(components)} topology repair started: method={repair_method}"
            )
            repair_func = (
                _repair_component_robust
                if repair_method == "robust"
                else _repair_component_default
            )
            repair_options = (
                {"max_voxel_num": max_voxel_num} if repair_method == "robust" else {}
            )
            component_vertices, component_faces, meshlib_mesh = repair_func(
                component_vertices,
                component_faces,
                component_strategy,
                num_threads,
                component_oriented,
                cached_component_topomesh,
                **repair_options,
            )
        else:
            LOGGER.info(
                f"component {component_index}/{len(components)} topology repair skipped: input topology is healthy"
            )

        self_intersection_fix_applied = False
        self_intersection_known_absent = False
        if fix_self_intersection:
            if not repair_required and pre_repair_self_intersected is not None:
                self_intersected = pre_repair_self_intersected
            else:
                self_intersected = detect.is_self_intersected(
                    component_vertices, component_faces, num_threads=num_threads
                )
            LOGGER.info(
                f"component {component_index}/{len(components)} self-intersection check: detected={self_intersected}"
            )
            if self_intersected:
                mesh_changed = True
                component_vertices, component_faces = _repair_self_intersections(
                    component_vertices, component_faces, meshlib_mesh
                )
                self_intersection_fix_applied = True
            else:
                self_intersection_known_absent = True
        else:
            LOGGER.info(
                f"component {component_index}/{len(components)} self-intersection check skipped: disabled"
            )

        if (
            not repair_required
            and pre_repair_self_intersected is False
            and not self_intersection_fix_applied
        ):
            self_intersection_known_absent = True

        _require_non_empty_mesh(component_vertices, component_faces, "component repair")
        component_inspection = _inspect_component_output(
            component_vertices,
            component_faces,
            component_strategy,
            num_threads,
            topology_known_healthy=not repair_required
            and not self_intersection_fix_applied,
            self_intersection_known_absent=self_intersection_known_absent,
        )
        if repair_method == "auto" and _component_needs_robust_fallback(
            component_inspection, fix_self_intersection
        ):
            mesh_changed = True
            LOGGER.warning(
                f"component {component_index}/{len(components)} auto repair falling back to robust: "
                f"manifold={component_inspection['is_manifold']}, closed={component_inspection['is_closed']}, "
                f"orientable={component_inspection['is_oriented']}, self_intersected={component_inspection['is_self_intersected']}"
            )
            component_vertices, component_faces, meshlib_mesh = (
                _repair_component_robust(
                    component_vertices,
                    component_faces,
                    component_strategy,
                    num_threads,
                    component_inspection["is_oriented"],
                    None,
                    max_voxel_num=max_voxel_num,
                )
            )
            _require_non_empty_mesh(
                component_vertices, component_faces, "auto robust repair"
            )
            component_inspection = _inspect_component_output(
                component_vertices,
                component_faces,
                component_strategy,
                num_threads,
                topology_known_healthy=False,
                self_intersection_known_absent=False,
            )

        repaired.append((component_vertices, component_faces))
        LOGGER.info(
            f"component {component_index}/{len(components)} output inspection: "
            f"manifold={component_inspection['is_manifold']}, closed={component_inspection['is_closed']}, "
            f"orientable={component_inspection['is_oriented']}, self_intersected={component_inspection['is_self_intersected']}"
        )
        LOGGER.info(
            f"component {component_index}/{len(components)} complete: vertices={len(component_vertices)}, faces={len(component_faces)}, "
            f"elapsed_ms={_elapsed_ms(component_started):.3f}"
        )

    LOGGER.info(
        f"stages 2-3 complete: components={len(repaired)}, elapsed_ms={_elapsed_ms(repair_stage_started):.3f}"
    )

    # Stage 4: union each transitive set of face-intersecting components.
    union_started = time.perf_counter()
    repaired = _union_intersecting_components(repaired, num_threads)
    LOGGER.info(
        f"stage 4 complete: merge_components={len(repaired)}, "
        f"elapsed_ms={_elapsed_ms(union_started):.3f}"
    )

    # Stage 5: collapse short edges, extract/orient shells and inspect output.
    merge_started = time.perf_counter()
    if mesh_changed:
        out_vertices, out_faces = _merge_components(repaired)
    else:
        # Internal cleanup can reorder indices even when it removes nothing.
        # Return the caller-provided arrays themselves without copying, so the
        # unchanged path preserves both their original order and object identity.
        out_vertices = v_data
        out_faces = f_data

    collapse_started = time.perf_counter()
    collapse_input_vertices, collapse_input_faces = len(out_vertices), len(out_faces)
    LOGGER.info(
        f"short-edge collapse started: vertices={collapse_input_vertices}, "
        f"faces={collapse_input_faces}, len_threshold={config.SHORT_EDGE_THRESHOLD}"
    )
    collapsed_vertices, collapsed_faces, short_edge_clear = (
        algorithm.collapse_short_edges(
            out_vertices,
            out_faces,
            len_threshold=config.SHORT_EDGE_THRESHOLD,
        )
    )
    if not short_edge_clear:
        LOGGER.warning("[collapse_short_edges]: Incomplete cleaning of short_edge")
    _require_non_empty_mesh(collapsed_vertices, collapsed_faces, "short-edge collapse")
    # A collapse removes faces; the builder may also split or drop vertices.
    # When counts are unchanged, only indexing/winding can differ. Preserve
    # caller identity on that path and leave orientation to TopoMesh below.
    if (
        len(collapsed_vertices) != collapse_input_vertices
        or len(collapsed_faces) != collapse_input_faces
    ):
        mesh_changed = True
        out_vertices, out_faces = collapsed_vertices, collapsed_faces
    collapsed_vertices = collapsed_faces = None
    LOGGER.info(
        f"short-edge collapse complete: vertices={collapse_input_vertices}->{len(out_vertices)}, "
        f"faces={collapse_input_faces}->{len(out_faces)}, "
        f"elapsed_ms={_elapsed_ms(collapse_started):.3f}"
    )

    output_topomesh = _make_topo_mesh(
        out_vertices, out_faces, component_strategy, num_threads
    )
    output_topology = output_topomesh.get_topo_info()
    if not mesh_changed:
        # get_oriented_mesh compacts/reorders even unchanged geometry. Check
        # winding in the original indexing before preserving caller identity.
        mesh_changed = not np.array_equal(
            output_topomesh.get_oriented_faces(), out_faces
        )
    if remove_nested_components:
        extraction_started = time.perf_counter()
        input_component_count = len(output_topology.components_sizes)
        input_face_count = len(out_faces)
        LOGGER.info(
            f"outer component extraction started: components={input_component_count}, "
            f"faces={input_face_count}"
        )
        oriented_vertices, oriented_faces = output_topomesh.extract_outer_components()
        _require_non_empty_mesh(
            oriented_vertices, oriented_faces, "outer component extraction"
        )
        output_topomesh = None
        if len(oriented_faces) != input_face_count:
            mesh_changed = True
            output_topology = _make_topo_mesh(
                oriented_vertices, oriented_faces, component_strategy, num_threads
            ).get_topo_info()
        LOGGER.info(
            f"outer component extraction complete: components={input_component_count}"
            f"->{len(output_topology.components_sizes)}, "
            f"removed_faces={input_face_count - len(oriented_faces)}, "
            f"elapsed_ms={_elapsed_ms(extraction_started):.3f}"
        )
    else:
        oriented_vertices, oriented_faces = output_topomesh.get_oriented_mesh()
    if mesh_changed:
        out_vertices, out_faces = oriented_vertices, oriented_faces
    if not _topology_is_healthy(output_topology):
        # Orienting conflicting patches can split vertices and change topology.
        output_topology = _make_topo_mesh(
            out_vertices, out_faces, component_strategy, num_threads
        ).get_topo_info()
    is_self_intersected = bool(
        detect.is_self_intersected(out_vertices, out_faces, num_threads=num_threads)
    )
    out_info = {
        "is_manifold": bool(
            output_topology.non_manifold_edges_num == 0
            and output_topology.non_manifold_vertices_num == 0
        ),
        "is_closed": bool(output_topology.boundary_edges_num == 0),
        "is_oriented": bool(output_topology.is_orientable),
        "is_self_intersected": is_self_intersected,
        # Compatibility field: residual intersections are now reported by the
        # merged self-intersection check, without another component-pair scan.
        "are_components_intersected": False,
        "is_unchanged": not mesh_changed,
    }
    log_method = (
        LOGGER.info
        if all(
            (
                out_info["is_manifold"],
                out_info["is_closed"],
                out_info["is_oriented"],
                not out_info["is_self_intersected"],
            )
        )
        else LOGGER.warning
    )
    log_method(
        f"stage 5 complete: is_manifold={out_info['is_manifold']}, is_closed={out_info['is_closed']}, "
        f"is_oriented={out_info['is_oriented']}, is_self_intersected={out_info['is_self_intersected']}, "
        f"elapsed_ms={_elapsed_ms(merge_started):.3f}"
    )
    LOGGER.info(
        f"pipeline complete: output_vertices={len(out_vertices)}, output_faces={len(out_faces)}, components={len(output_topology.components_sizes)}, "
        f"is_unchanged={out_info['is_unchanged']}, merge_elapsed_ms={_elapsed_ms(merge_started):.3f}, total_elapsed_ms={_elapsed_ms(pipeline_started):.3f}"
    )
    out_info["num_vertices"] = len(out_vertices)
    out_info["num_faces"] = len(out_faces)
    return out_vertices, out_faces, out_info


if __name__ == "__main__":
    import argparse
    import json
    from pathlib import Path

    format_up_axis = {
        "glb": "y",
        "obj": "y",
        "stl": "z",
        "ply": "z",
    }

    def convert_vertices_for_output_axis_in_place(
        vertices: np.ndarray, input_format: str, output_format: str
    ) -> np.ndarray:
        input_axis = format_up_axis[input_format]
        output_axis = format_up_axis[output_format]
        if input_axis == output_axis:
            return vertices

        if input_axis == "z" and output_axis == "y":
            original_y = vertices[:, 1].copy()
            vertices[:, 1] = vertices[:, 2]
            vertices[:, 2] = -original_y
            return vertices
        if input_axis == "y" and output_axis == "z":
            original_y = vertices[:, 1].copy()
            vertices[:, 1] = -vertices[:, 2]
            vertices[:, 2] = original_y
            return vertices

        raise ValueError(
            f"unsupported up-axis conversion: {input_format}({input_axis}) -> "
            f"{output_format}({output_axis})"
        )

    pipeline_options = {
        "repair_method": "auto",
        "split_components": False,
        "component_strategy": "area",
        "component_threshold": 0.05,
        "fix_self_intersection": False,
        "num_threads": 8,
        "remove_nested_components": False,
    }

    parser = argparse.ArgumentParser(description="Run the mesh-repair pipeline locally")
    parser.add_argument(
        "input_model",
        help="input mesh path",
    )
    parser.add_argument(
        "--output",
        default=None,
        help="output mesh path; defaults to <input_stem>_repaired.glb",
    )
    parser.add_argument(
        "--info",
        default=None,
        help="output JSON path; defaults to the output GLB path with .json suffix",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Replace existing output files explicitly",
    )
    args = parser.parse_args()
    input_path = Path(args.input_model).expanduser().resolve()
    if not input_path.is_file():
        parser.error(f"input mesh does not exist or is not a file: {input_path}")
    input_format = input_path.suffix.lower().lstrip(".")
    if input_format not in format_up_axis:
        parser.error(
            f"input mesh path must end with one of: {', '.join(sorted(format_up_axis))}"
        )
    output_path = (
        Path(args.output).expanduser().resolve()
        if args.output
        else input_path.with_name(f"{input_path.stem}_repaired.glb")
    )
    output_format = output_path.suffix.lower().lstrip(".")
    if output_format not in format_up_axis:
        parser.error(
            "output mesh path must end with one of: "
            f"{', '.join(sorted(format_up_axis))}"
        )
    if output_path == input_path:
        parser.error("output mesh path must not overwrite the input mesh")
    info_path = (
        Path(args.info).expanduser().resolve()
        if args.info
        else output_path.with_suffix(".json")
    )

    if info_path in (input_path, output_path):
        parser.error("the output report must differ from the input and output meshes")
    for destination in (output_path, info_path):
        if destination.exists() and not args.overwrite:
            parser.error(
                f"output already exists: {destination}; use --overwrite to replace it"
            )

    import os
    import tempfile
    from mesh_repair_advanced.io import load_mesh, save_mesh
    from mesh_repair_advanced.models import MeshData

    if input_format != "stl" or output_format != "stl":
        import trimesh

    def publish(path, write):
        path.parent.mkdir(parents=True, exist_ok=True)
        descriptor, staged = tempfile.mkstemp(dir=path.parent, suffix=path.suffix)
        os.close(descriptor)
        try:
            write(Path(staged))
            if args.overwrite:
                os.replace(staged, path)
            else:
                os.link(staged, path)
        finally:
            Path(staged).unlink(missing_ok=True)

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    print(f"Loading mesh: {input_path}", flush=True)
    if input_format == "stl":
        loaded = load_mesh(input_path)
    else:
        loaded = trimesh.load(input_path, process=False)
        if isinstance(loaded, trimesh.Scene):
            loaded = loaded.to_mesh()
        if not isinstance(loaded, trimesh.Trimesh) or loaded.is_empty:
            raise ValueError(f"{input_path} does not contain a non-empty triangle mesh")
    vertices = np.ascontiguousarray(loaded.vertices, dtype=np.float64)
    faces = np.ascontiguousarray(loaded.faces, dtype=np.int64)
    if vertices.ndim != 2 or vertices.shape[1] != 3:
        raise ValueError(f"invalid vertex shape: {vertices.shape}")
    if faces.ndim != 2 or faces.shape[1] != 3:
        raise ValueError(f"mesh is not triangular: face shape={faces.shape}")

    print(
        "Running pipeline: "
        + json.dumps(pipeline_options, ensure_ascii=False, sort_keys=True),
        flush=True,
    )
    started_at = time.perf_counter()
    out_vertices, out_faces, out_info = pipeline(vertices, faces, **pipeline_options)
    pipeline_seconds = time.perf_counter() - started_at

    out_vertices = convert_vertices_for_output_axis_in_place(
        out_vertices, input_format, output_format
    )
    if output_format == "stl":
        save_mesh(
            MeshData(out_vertices, out_faces), output_path, overwrite=args.overwrite
        )
    else:
        output_mesh = trimesh.Trimesh(
            vertices=out_vertices, faces=out_faces, process=False
        )
        publish(
            output_path,
            lambda staged: output_mesh.export(staged, file_type=output_format),
        )

    result = {
        "input_model": str(input_path),
        "output_model": str(output_path),
        "output_info": str(info_path),
        "parameters": pipeline_options,
        "input_vertices": int(len(vertices)),
        "input_faces": int(len(faces)),
        "output_vertices": int(len(out_vertices)),
        "output_faces": int(len(out_faces)),
        "pipeline_seconds": pipeline_seconds,
        "topology": out_info,
    }
    publish(
        info_path,
        lambda staged: staged.write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
        ),
    )

    print(json.dumps(result, ensure_ascii=False, indent=2), flush=True)
