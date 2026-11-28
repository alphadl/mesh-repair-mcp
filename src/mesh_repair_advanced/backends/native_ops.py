"""Native geometry kernels shared by the legacy pipeline and agent backend.

Import this module only in native workers. MeshLib imports stay local so the
public SDK remains usable without the optional native dependencies.
"""

from __future__ import annotations
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import dataclass
import heapq
from itertools import count
import logging
import time
from typing import Any, Dict, List, Optional, Tuple
import numpy as np
from numpy.typing import NDArray
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pymeshutils import algorithm, detect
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


def _elapsed_ms(started_at: float) -> float:
    return (time.perf_counter() - started_at) * 1000.0


def _make_topo_mesh(
    vertices: FloatArray,
    faces: IntArray,
    component_strategy: str,
    num_threads: int,
) -> detect.TopoMesh:
    from pymeshutils import detect

    return detect.TopoMesh(
        vertices,
        faces,
        remove_invalid_duplicate_faces=False,
        component_compare_strategy=component_strategy,
        num_threads=num_threads,
    )


def _topology_is_healthy(topo_info: detect.TopoInfo) -> bool:
    return bool(
        topo_info.non_manifold_edges_num == 0
        and topo_info.non_manifold_vertices_num == 0
        and topo_info.boundary_edges_num == 0
        and topo_info.is_orientable
    )


def _select_components(
    whole_mesh: detect.TopoMesh,
    absolute_threshold: float,
    component_strategy: str,
    num_threads: int,
) -> List[MeshArraysWithOrientInfo]:
    components = []
    # Inspect original topology before orientation can split conflicting patches.
    # split_components preserves descending metric order; apply the cap only
    # after filtering so rejected fragments do not consume retained slots.
    for vertices, faces in whole_mesh.split_components(threshold=0, fix_orient=False):
        if len(components) >= config.MAX_COMPONENT_NUM:
            break
        topo_mesh = _make_topo_mesh(vertices, faces, component_strategy, num_threads)
        info = topo_mesh.get_topo_info()
        metric = (
            topo_mesh.get_total_area() if component_strategy == "area" else len(faces)
        )
        if metric < absolute_threshold and not _topology_is_healthy(info):
            continue
        if info.is_orientable:
            faces = topo_mesh.get_oriented_faces()
        components.append((vertices, faces, bool(info.is_orientable), topo_mesh))
    return components


def _component_voxel_limits(components: List[MeshArraysWithOrientInfo]) -> List[int]:
    """Allocate linear diagonal-scaled budgets from the selected input geometry."""
    maximum = int(config.MAX_VOXEL_NUM)
    minimum = int(config.MIN_VOXEL_NUM)
    if not 0 < minimum <= maximum:
        raise ValueError("voxel limits must satisfy 0 < MIN_VOXEL_NUM <= MAX_VOXEL_NUM")
    diagonals = [float(np.linalg.norm(np.ptp(v, axis=0))) for v, _, _, _ in components]
    longest = max(diagonals)
    if not np.isfinite(longest) or longest <= 0:
        raise ValueError("voxel budgeting requires finite, non-zero component extent")
    return [
        max(minimum, min(maximum, int(maximum * (diagonal / longest))))
        for diagonal in diagonals
    ]


def _repair_component_default(
    vertices: FloatArray,
    faces: IntArray,
    component_strategy: str,
    num_threads: int,
    is_oriented: bool,
    cached_topomesh: Optional[detect.TopoMesh],
) -> Tuple[FloatArray, IntArray, Any]:
    topo_mesh = (
        _make_topo_mesh(vertices, faces, component_strategy, num_threads)
        if cached_topomesh is None
        else cached_topomesh
    )
    topo_info = topo_mesh.get_topo_info()
    LOGGER.info(
        f"default repair topology: boundary_edges={topo_info.boundary_edges_num}, "
        f"non_manifold_edges={topo_info.non_manifold_edges_num}, "
        f"non_manifold_vertices={topo_info.non_manifold_vertices_num}, "
        f"orientable={bool(topo_info.is_orientable)}, "
        f"components={len(topo_info.components_sizes)}"
    )

    if topo_info.non_manifold_vertices_num:
        before_faces = len(faces)
        vertices, faces = topo_mesh.remove_non_manifolds()
        _require_non_empty_mesh(vertices, faces, "non-manifold removal")
        LOGGER.info(
            f"default repair removed non-manifolds: faces_before={before_faces}, "
            f"faces_after={len(faces)}"
        )
        topo_mesh = _make_topo_mesh(vertices, faces, component_strategy, num_threads)

    if not topo_mesh.get_is_orientable():
        LOGGER.info(f"default repair converting triangle soup to an orientable mesh")
        vertices, faces = topo_mesh.get_oriented_mesh(delete_conflict_faces=True)
    elif not is_oriented:
        LOGGER.info(f"default repair fixing mesh orientation")
        faces = topo_mesh.get_oriented_faces()
    topo_mesh = None

    mesh = _meshlib_mesh_from_arrays(vertices, faces)
    filled_holes = _fill_all_holes(mesh)
    LOGGER.info(
        f"default repair hole filling complete: filled_holes={filled_holes}, metric=complex"
    )
    return _orient_repaired_mesh(mesh, component_strategy, num_threads, "hole filling")


def _repair_component_robust(
    vertices: FloatArray,
    faces: IntArray,
    component_strategy: str,
    num_threads: int,
    is_oriented: bool,
    cached_topomesh: Optional[detect.TopoMesh],
    max_voxel_num: Optional[int] = None,
    *,
    keep_largest: bool = True,
) -> Tuple[FloatArray, IntArray, Any]:
    from meshlib import mrmeshpy

    topo_mesh = (
        _make_topo_mesh(vertices, faces, component_strategy, num_threads)
        if cached_topomesh is None
        else cached_topomesh
    )
    if not topo_mesh.get_is_orientable():
        LOGGER.info(f"robust repair converting triangle soup to an orientable mesh")
        vertices, faces = topo_mesh.get_oriented_mesh(delete_conflict_faces=False)
        _require_non_empty_mesh(vertices, faces, "orientation repair")
    elif not is_oriented:
        LOGGER.info(f"default repair fixing mesh orientation")
        faces = topo_mesh.get_oriented_faces()
    topo_mesh = None

    input_face_count = len(faces)
    mesh = _meshlib_mesh_from_arrays(vertices, faces)
    params = mrmeshpy.OffsetParameters()
    max_voxel_num = config.MAX_VOXEL_NUM if max_voxel_num is None else max_voxel_num
    params.voxelSize = _limited_offset_voxel_size(mesh, vertices, max_voxel_num)
    has_boundary = bool(len(mrmeshpy.findRightBoundary(mesh.topology)))
    if has_boundary:
        params.signDetectionMode = mrmeshpy.SignDetectionMode.HoleWindingRule
    LOGGER.info(
        f"robust repair offset started: input_faces={input_face_count}, "
        f"voxel_size={params.voxelSize:.9g}, has_boundary={has_boundary}, "
        f"max_voxels={max_voxel_num}"
    )
    # INFO：如果offsetmesh是基于openvdb的，多层嵌套壳体只有外层的会被考虑
    offset_mesh = mrmeshpy.offsetMesh(mesh, 0.0, params)
    if offset_mesh.topology.numValidFaces() == 0:
        LOGGER.warning(
            "robust repair offset produced an empty mesh; flipping input orientation and retrying once"
        )
        mesh.topology.flipOrientation()
        # The first attempt caches winding-number dipoles that depend on orientation.
        mesh.invalidateCaches(pointsChanged=False)
        offset_mesh = mrmeshpy.offsetMesh(mesh, 0.0, params)
    mesh = offset_mesh
    removed_component_faces = (
        _keep_largest_meshlib_component(mesh) if keep_largest else 0
    )

    output_face_count = int(mesh.topology.numValidFaces())
    target_face_count = max(input_face_count, config.ROBUST_REPAIR_MIN_FACE_NUM)
    LOGGER.info(
        f"robust repair offset complete: reconstructed_faces={output_face_count}, "
        f"target_faces={target_face_count}"
    )
    if output_face_count > target_face_count:
        mesh.packOptimally()
        settings = mrmeshpy.DecimateSettings()
        settings.maxDeletedFaces = output_face_count - target_face_count
        settings.subdivideParts = num_threads
        # Preserve existing holes and cracks: no collapse or flip may touch an
        # input-boundary vertex, so decimation cannot enlarge the boundary.
        settings.touchNearBdEdges = False
        settings.touchBdVerts = False
        mrmeshpy.decimateMesh(mesh, settings)
        LOGGER.info(
            f"robust repair decimation complete: requested_deleted_faces="
            f"{output_face_count - target_face_count}"
        )

    LOGGER.info(
        f"robust repair component filtering complete: "
        f"removed_faces={removed_component_faces}, "
        f"remaining_faces={int(mesh.topology.numValidFaces())}"
    )
    return _orient_repaired_mesh(
        mesh, component_strategy, num_threads, "robust offset repair"
    )


def _orient_repaired_mesh(
    mesh: Any, component_strategy: str, num_threads: int, operation: str
) -> Tuple[FloatArray, IntArray, Any]:
    """Use the volume sign only when its certified interval excludes zero."""
    from pymeshutils import algorithm

    vertices, faces = _arrays_from_meshlib(mesh)
    _require_non_empty_mesh(vertices, faces, operation)
    lower, upper = algorithm.get_volume_range(vertices, faces, num_threads=num_threads)
    if upper < 0.0:
        mesh.topology.flipOrientation()
        mesh.invalidateCaches(pointsChanged=False)
        vertices, faces = _arrays_from_meshlib(mesh)
    elif not lower > 0.0:
        LOGGER.info(
            f"{operation} orientation using TopoMesh: volume_range=({lower}, {upper})"
        )
        vertices, faces = _make_topo_mesh(
            vertices, faces, component_strategy, num_threads
        ).get_oriented_mesh()
        # Keep the cached MeshLib object consistent for self-intersection repair.
        mesh = _meshlib_mesh_from_arrays(vertices, faces)
    return vertices, faces, mesh


def _keep_largest_meshlib_component(mesh: Any) -> int:
    """Delete every component except MeshLib's largest-by-area component."""
    from meshlib import mrmeshpy

    valid_faces = mesh.topology.getValidFaces()
    valid_face_count = int(valid_faces.count())
    if valid_face_count == 0:
        return 0

    largest_component = mrmeshpy.MeshComponents.getLargestComponent(mesh)
    removed_faces = valid_faces - largest_component
    removed_face_count = int(removed_faces.count())
    if removed_face_count:
        mesh.deleteFaces(removed_faces)
    return removed_face_count


def _meshlib_mesh_from_arrays(
    vertices: FloatArray, faces: IntArray, allow_non_manifold_edges: bool = False
) -> Any:
    from meshlib import mrmeshnumpy, mrmeshpy

    settings = mrmeshpy.MeshBuilderSettings()
    settings.allowNonManifoldEdge = allow_non_manifold_edges
    return mrmeshnumpy.meshFromFacesVerts(
        np.ascontiguousarray(faces, dtype=np.int32),
        np.ascontiguousarray(vertices, dtype=np.float64),
        settings,
        True,
    )


def _fill_all_holes(mesh: Any, *, keep_largest: bool = True) -> int:
    """Close boundaries with compact patches that respect local curvature.

    Distance to the input surface alone is a poor objective for an actual
    opening: the missing surface is absent from that reference. On a curved
    channel it rewards long triangles that hug or cross the existing walls.
    The complex metric balances area, aspect ratio and dihedral angles instead.
    It is normalized for each hole, so rebuild it for every boundary loop.
    """
    from meshlib import mrmeshpy

    removed_component_faces = (
        _keep_largest_meshlib_component(mesh) if keep_largest else 0
    )
    if removed_component_faces:
        LOGGER.info(
            f"default repair pre-fill component filtering complete: "
            f"removed_faces={removed_component_faces}, "
            f"remaining_faces={int(mesh.topology.numValidFaces())}"
        )

    # A fill does not renumber existing edges, so representatives collected
    # before mutation remain valid for the other boundary loops.
    boundaries = mrmeshpy.findRightBoundary(mesh.topology)
    filled_holes = 0
    for boundary in boundaries:
        if len(boundary):
            fill_params = mrmeshpy.FillHoleParams()
            fill_params.metric = mrmeshpy.getComplexFillMetric(mesh, boundary[0])
            fill_params.multipleEdgesResolveMode = (
                mrmeshpy.FillHoleParams.MultipleEdgesResolveMode.Strong
            )
            mrmeshpy.fillHole(mesh, boundary[0], fill_params)
            filled_holes += 1
    return filled_holes


def _limited_offset_voxel_size(
    mesh: Any, vertices: FloatArray, max_voxel_num: Optional[int] = None
) -> float:
    from meshlib import mrmeshpy

    max_voxel_num = config.MAX_VOXEL_NUM if max_voxel_num is None else max_voxel_num
    voxel_size = float(mrmeshpy.suggestVoxelSize(mesh, float(max_voxel_num)))
    if np.isfinite(voxel_size) and voxel_size > 0.0:
        return voxel_size

    # suggestVoxelSize can return a non-finite value for planar geometry.
    # The cubic bound is conservative: every non-zero AABB dimension then
    # contains at most cbrt(max_voxel_num) samples.
    extent = np.ptp(np.asarray(vertices, dtype=np.float64), axis=0)
    max_extent = float(np.max(extent))
    if not np.isfinite(max_extent) or max_extent <= 0.0:
        raise ValueError("robust repair requires a mesh with non-zero extent")
    fallback_voxel_size = max_extent / np.cbrt(float(max_voxel_num))
    LOGGER.info(
        f"robust repair using planar voxel-size fallback: suggested={voxel_size}, "
        f"fallback={fallback_voxel_size:.9g}"
    )
    return fallback_voxel_size


def _repair_self_intersections(
    vertices: FloatArray,
    faces: IntArray,
    mesh: Optional[Any],
    *,
    keep_largest: bool = True,
) -> MeshArrays:
    from meshlib import mrmeshpy

    if mesh is None:
        LOGGER.info(f"self-intersection repair building a MeshLib mesh")
        mesh = _meshlib_mesh_from_arrays(vertices, faces)
    input_face_count = len(faces)
    settings = mrmeshpy.FixSelfIntersectionSettings()
    settings.method = mrmeshpy.FixSelfIntersectionMethod.CutAndFill
    settings.mimicPatch = True
    LOGGER.info(
        f"self-intersection repair started: method=CutAndFill, "
        f"mimic_patch={settings.mimicPatch}, "
        f"subdivide_edge_len={settings.subdivideEdgeLen:.9g}, "
        f"faces={input_face_count}"
    )
    mrmeshpy.localFixSelfIntersections(mesh, settings)
    if keep_largest:
        _keep_largest_meshlib_component(mesh)
    repaired_vertices, repaired_faces = _arrays_from_meshlib(mesh)
    LOGGER.info(
        f"self-intersection repair complete: faces_before={input_face_count}, "
        f"faces_after={len(repaired_faces)}"
    )
    return repaired_vertices, repaired_faces


def _arrays_from_meshlib(mesh: Any) -> MeshArrays:
    from meshlib import mrmeshnumpy

    # Several MeshLib operations leave invalid elements in the topology.
    mesh.pack()
    vertices = np.ascontiguousarray(mrmeshnumpy.getNumpyVerts(mesh), dtype=np.float64)
    faces = np.ascontiguousarray(
        mrmeshnumpy.getNumpyFaces(mesh.topology), dtype=np.int32
    )
    return vertices, faces


def _inspect_component_output(
    vertices: FloatArray,
    faces: IntArray,
    component_strategy: str,
    num_threads: int,
    topology_known_healthy: bool,
    self_intersection_known_absent: bool,
) -> Dict[str, bool]:
    from pymeshutils import detect

    if topology_known_healthy:
        is_manifold = True
        is_closed = True
        is_oriented = True
    else:
        topo_info = _make_topo_mesh(
            vertices, faces, component_strategy, num_threads
        ).get_topo_info()
        is_manifold = bool(
            topo_info.non_manifold_edges_num == 0
            and topo_info.non_manifold_vertices_num == 0
        )
        is_closed = bool(topo_info.boundary_edges_num == 0)
        is_oriented = bool(topo_info.is_orientable)

    if self_intersection_known_absent:
        is_self_intersected = False
    else:
        is_self_intersected = bool(
            detect.is_self_intersected(vertices, faces, num_threads=num_threads)
        )

    return {
        "is_manifold": is_manifold,
        "is_closed": is_closed,
        "is_oriented": is_oriented,
        "is_self_intersected": is_self_intersected,
    }


def _healthy_component_inspection() -> Dict[str, bool]:
    return {
        "is_manifold": True,
        "is_closed": True,
        "is_oriented": True,
        "is_self_intersected": False,
    }


def _component_needs_robust_fallback(
    inspection: Dict[str, bool], include_self_intersection: bool
) -> bool:
    has_topology_defect = not all(
        (
            inspection["is_manifold"],
            inspection["is_closed"],
            inspection["is_oriented"],
        )
    )
    return has_topology_defect or (
        include_self_intersection and inspection["is_self_intersected"]
    )


def _component_intersection_sets(
    components: List[MeshArrays], bounds: List[MeshBounds], num_threads: int
) -> List[List[int]]:
    """Connected components of the face-intersection graph, including singletons."""
    from pymeshutils import detect

    parents = list(range(len(components)))

    def root(index: int) -> int:
        while parents[index] != index:
            parents[index] = parents[parents[index]]
            index = parents[index]
        return index

    for first in range(len(components)):
        for second in range(first + 1, len(components)):
            if not _bounds_intersect(bounds[first], bounds[second]):
                continue
            LOGGER.info(
                f"component intersection exact check: first={first + 1}, "
                f"second={second + 1}"
            )
            v_first, f_first = components[first]
            v_second, f_second = components[second]
            if detect.do_meshes_face_intersect(
                v_first,
                f_first,
                v_second,
                f_second,
                num_threads=num_threads,
            ):
                parents[root(second)] = root(first)
                LOGGER.info(
                    f"component intersection detected: first={first + 1}, "
                    f"second={second + 1}"
                )

    groups: Dict[int, List[int]] = {}
    for index in range(len(components)):
        groups.setdefault(root(index), []).append(index)
    return list(groups.values())


@dataclass
class _UnionComponent:
    bounds: MeshBounds
    face_count: int
    arrays: Optional[MeshArrays] = None
    mesh: Optional[algorithm.MeshEpeck] = None

    def exact_mesh(self) -> algorithm.MeshEpeck:
        from pymeshutils import algorithm

        if self.mesh is None:
            # Component selection/repair has already oriented each operand.
            self.mesh = algorithm.make_mesh_epeck(*self.arrays, is_input_oriented=True)
        return self.mesh

    def mesh_arrays(self) -> MeshArrays:
        if self.arrays is None:
            self.arrays = self.mesh.extract_data()[:2]
        return self.arrays


def _union_component_pair(
    first: _UnionComponent, second: _UnionComponent
) -> Tuple[_UnionComponent, Optional[_UnionComponent]]:
    """Return the continuing mesh and, on failure, an operand kept for final merge."""
    from pymeshutils import algorithm, detect

    try:
        mesh, _ = algorithm.mesh_boolean_epeck(
            first.exact_mesh(),
            second.exact_mesh(),
            "union",
            check_watertight=True,
            split_by_source=False,
        )
        if mesh.is_empty():
            raise RuntimeError("boolean union produced an empty mesh")
    except (RuntimeError, ValueError):
        # Booleans work on copies internally, so the operands remain intact.
        # Use one native thread per worker to respect the pipeline thread cap.
        first_self_intersected = bool(
            detect.is_self_intersected(*first.mesh_arrays(), num_threads=1)
        )
        second_self_intersected = bool(
            detect.is_self_intersected(*second.mesh_arrays(), num_threads=1)
        )
        if not first_self_intersected and not second_self_intersected:
            raise
        if first_self_intersected != second_self_intersected:
            deferred, retained = (
                (first, second) if first_self_intersected else (second, first)
            )
        else:
            deferred, retained = (
                (first, second)
                if first.face_count <= second.face_count
                else (second, first)
            )
        LOGGER.warning(
            f"boolean union failed: first_faces={first.face_count}, second_faces={second.face_count}, "
            f"first_self_intersected={first_self_intersected}, second_self_intersected={second_self_intersected}, "
            f"deferred_faces={deferred.face_count}, retained_faces={retained.face_count}"
        )
        return retained, deferred

    bounds = (
        np.minimum(first.bounds[0], second.bounds[0]),
        np.maximum(first.bounds[1], second.bounds[1]),
    )
    LOGGER.info(
        f"boolean union complete: first_faces={first.face_count}, second_faces={second.face_count}, "
        f"output_faces={mesh.num_faces()}"
    )
    return _UnionComponent(bounds, mesh.num_faces(), mesh=mesh), None


def _union_intersecting_components(
    components: List[MeshArrays], num_threads: int
) -> List[MeshArrays]:
    if len(components) < 2:
        return components
    bounds = [
        (np.min(vertices, axis=0), np.max(vertices, axis=0))
        for vertices, _ in components
    ]
    groups = _component_intersection_sets(components, bounds, num_threads)
    final_components: List[MeshArrays] = []
    heaps = []
    sequence = count()
    for group in groups:
        if len(group) == 1:
            final_components.append(components[group[0]])
            continue
        heap = [
            (
                len(components[index][1]),
                next(sequence),
                _UnionComponent(
                    bounds[index], len(components[index][1]), arrays=components[index]
                ),
            )
            for index in group
        ]
        heapq.heapify(heap)
        heaps.append(heap)
    if not heaps:
        return final_components

    LOGGER.info(
        f"component unions started: intersection_sets={len(heaps)}, num_threads={num_threads}"
    )
    # A worker owns both operands exclusively. Independent pairs within the
    # same set can run alongside pairs from other sets; completed results go
    # back into that set's face-count heap without an exact-to-double roundtrip.
    with ThreadPoolExecutor(max_workers=num_threads) as executor:
        pending = {}
        while True:
            while len(pending) < num_threads:
                ready = [index for index, heap in enumerate(heaps) if len(heap) >= 2]
                if not ready:
                    break
                group_index = min(ready, key=lambda index: (heaps[index][0][0], index))
                heap = heaps[group_index]
                first = heapq.heappop(heap)[2]
                second = heapq.heappop(heap)[2]
                pending[executor.submit(_union_component_pair, first, second)] = (
                    group_index
                )
            if not pending:
                break
            completed, _ = wait(pending, return_when=FIRST_COMPLETED)
            for future in completed:
                group_index = pending.pop(future)
                retained, deferred = future.result()
                if deferred is not None:
                    final_components.append(deferred.mesh_arrays())
                heapq.heappush(
                    heaps[group_index], (retained.face_count, next(sequence), retained)
                )

    for heap in heaps:
        final_components.append(heap[0][2].mesh_arrays())
    return final_components


def _bounds_intersect(first: MeshBounds, second: MeshBounds) -> bool:
    return bool(np.all(first[1] >= second[0]) and np.all(second[1] >= first[0]))


def _merge_components(components: List[MeshArrays]) -> MeshArrays:
    vertex_count = sum(len(vertices) for vertices, _ in components)
    face_count = sum(len(faces) for _, faces in components)
    vertices = np.empty((vertex_count, 3), dtype=np.float64)
    faces = np.empty((face_count, 3), dtype=np.int32)

    vertex_offset = 0
    face_offset = 0
    for component_vertices, component_faces in components:
        next_vertex = vertex_offset + len(component_vertices)
        next_face = face_offset + len(component_faces)
        vertices[vertex_offset:next_vertex] = component_vertices
        faces[face_offset:next_face] = component_faces + vertex_offset
        vertex_offset = next_vertex
        face_offset = next_face
    return vertices, faces


def _require_non_empty_mesh(
    vertices: FloatArray, faces: IntArray, operation: str
) -> None:
    if len(vertices) == 0 or len(faces) == 0:
        raise ValueError(f"{operation} produced an empty mesh")


def _validate_pipeline_inputs(**values: Any) -> None:
    """Fail early before invalid arrays reach native geometry libraries."""
    vertices = values["v_data"]
    faces = values["f_data"]
    if (
        not isinstance(vertices, np.ndarray)
        or vertices.ndim != 2
        or vertices.shape[1] != 3
        or len(vertices) == 0
    ):
        raise ValueError("v_data must be a non-empty numpy array with shape (N, 3)")
    if (
        not isinstance(faces, np.ndarray)
        or faces.ndim != 2
        or faces.shape[1] != 3
        or len(faces) == 0
    ):
        raise ValueError("f_data must be a non-empty numpy array with shape (M, 3)")
    if not np.issubdtype(vertices.dtype, np.floating):
        raise ValueError("v_data must use a floating-point dtype")
    if not np.issubdtype(faces.dtype, np.integer):
        raise ValueError("f_data must use an integer dtype")
    if not np.isfinite(vertices).all():
        raise ValueError("v_data must contain only finite coordinates")
    if int(np.min(faces)) < 0 or int(np.max(faces)) >= len(vertices):
        raise ValueError("f_data contains out-of-range vertex indices")
    if values["repair_method"] not in {"default", "robust", "auto"}:
        raise ValueError("repair_method must be 'default', 'robust', or 'auto'")
    if values["component_strategy"] not in {"count", "area"}:
        raise ValueError("component_strategy must be 'count' or 'area'")
    if not isinstance(values["split_components"], bool):
        raise ValueError("split_components must be boolean")
    if not isinstance(values["fix_self_intersection"], bool):
        raise ValueError("fix_self_intersection must be boolean")
    if not isinstance(values["remove_nested_components"], bool):
        raise ValueError("remove_nested_components must be boolean")
    threshold = values["component_threshold"]
    if isinstance(threshold, bool) or not isinstance(
        threshold, (int, float, np.integer, np.floating)
    ):
        raise ValueError("component_threshold must be a number")
    if not np.isfinite(float(threshold)) or not 0.0 <= float(threshold) <= 1.0:
        raise ValueError("component_threshold must be between 0.0 and 1.0")
    if isinstance(values["num_threads"], bool) or not isinstance(
        values["num_threads"], int
    ):
        raise ValueError("num_threads must be an integer")
    if values["num_threads"] < 1:
        raise ValueError("num_threads must be at least 1")
