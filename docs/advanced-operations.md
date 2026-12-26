# Advanced geometry operations

Pass an operation name to `mesh_apply`, or send several operations together with `mesh_apply_batch`. The registry has **28 distinct operation names**. To see which ones your backend offers, call `mesh_capabilities` with `{"backend": "blender"}`, `{"backend": "numpy"}` or `{"backend": "native"}`. Each entry includes its parameters. For an open session, `mesh_session_inspect` gives its backend and edit policy.

| Backend | Operations registered | What it needs |
| --- | ---: | --- |
| NumPy | 3 | Python and NumPy, included in the base install. Regular inspection includes a bounded floating-point triangle intersection search. |
| Blender | 26 | A usable Blender installation. Configure its executable for sessions or run the Blender backend inside Blender's Python. Ordinary inspection's BVH search excludes pairs with shared vertices. |
| Native | 8 | Compatible `pymeshutils` and MeshLib binaries for the same platform and Python ABI. The `meshlib` extra and its compatibility alias `native` install MeshLib only. Users must supply a compatible `pymeshutils` separately. |

Some operations appear in more than one backend. The regular test suite exercises NumPy and Blender. Running the native operations requires both native libraries. See [dependencies and supported file types](dependencies.md).

## Reading a self-intersection result

NumPy inspection uses `triangle_clipping_float64` with up to 4,096 triangle tests and 250,000 broad-phase comparisons per mesh. It examines triangles with shared indices and allows ordinary edge and vertex contact. The `self_intersection_details` preview includes at most eight pairs with zero-based face indices, the budget, coverage and reasons for incomplete coverage.

- `self_intersection: true` means the search found a violation, even if it stopped early.
- `false` means the floating-point search completed at the stated tolerance and found no violation.
- `null` means the search could not decide. Check the coverage reasons and budget before proceeding.

`self_intersection_verified` records full floating-point coverage for the NumPy check. Near-tolerance ambiguity can prevent that result even when the budget suffices. A completed search covers triangles of the inspected mesh only.

For a separate check on an advanced session, call `mesh_verify` with its `session_id`. The default verification limits are 200,000 triangle tests, 2,000,000 broad-phase comparisons and 200 reported pairs. Adjust `options.max_tests`, `options.max_broadphase_tests` and `options.max_pairs` as needed. Read `verification.checks.self_intersections` and `verification.metrics.intersections` for the verdict and supporting pairs. Verification leaves the geometry and version unchanged.

[View all comparisons and download the models](visual-guide.md) · [Reproduce the gallery](../examples/visual_gallery/README.md)

## Cleaning, shells and reconstruction

| Operation | Backend | Intended effect and limits |
| --- | --- | --- |
| `clean` · [3D](https://liamding.cc/mesh-repair-mcp/gallery/#duplicated-fins) | NumPy, Blender, native | Removes duplicate or degenerate faces and unused vertices, and can merge exactly coincident vertices. This advanced operation can join coincident seams. |
| `orient` · [3D](https://liamding.cc/mesh-repair-mcp/gallery/#inward-spring) | NumPy, Blender, native | Reconciles face winding. Choose the [shell mode](#orienting-hollow-models) to match the intended cavities or independent parts. |
| `fill_holes` · [3D](https://liamding.cc/mesh-repair-mcp/gallery/#cap-opening) | Blender, native | Fills boundaries under `allow_fill_holes`. Blender can filter by loop size and region. Native fills all loops and accepts only `max_edges: 0`. |
| `fix_self_intersections` · [3D](https://liamding.cc/mesh-repair-mcp/gallery/#fix-self-intersections) | Blender, native | Attempts a repair. Blender uses local smoothing around detected intersections and may soften detail. Native uses its kernel on cleaned, manifold, orientable input. |
| `voxel_remesh` · [3D](https://liamding.cc/mesh-repair-mcp/gallery/#voxel-joint) | Blender, native | Reconstructs geometry under `allow_voxel_remesh`. Blender takes `voxel_size`. Native takes `max_voxel_num`. Thin walls, detail and cavities require inspection. |
| `union_components` · [3D](https://liamding.cc/mesh-repair-mcp/gallery/#union-components) | Blender, native | Boolean union under `allow_union`. Closed, suitable operands are required. Review whether distinct parts should be fused. |
| `remove_nested_shells` · [Schematic](visual-guide.md#remove_nested_shells) | Native | Extracts the outer components of suitable closed shells under `allow_component_removal`. This can remove legitimate internal walls. |
| `collapse_short_edges` · [Schematic](visual-guide.md#collapse_short_edges) | Native | Collapses edges below a length threshold in input units across the mesh. |
| `remove_loose_geometry` · [3D](https://liamding.cc/mesh-repair-mcp/gallery/#loose-vertices) | NumPy, Blender | Removes unreferenced vertices while retaining coincident, separately indexed vertices that are in use. The triangle representation has no separate wire-edge channel. |

## Local edits, boundaries and shape

Each operation below uses the Blender backend. Lengths are in mesh coordinates. Choose an advanced session policy when opening the asset. `surface` is the default, `solid` requires closure and permits hole filling, and `aigc` additionally permits voxel remeshing. Other destructive actions have their own permissions.

| Operation | Controls and scope |
| --- | --- |
| `weld_vertices` · [3D](https://liamding.cc/mesh-repair-mcp/gallery/#weld-vertices) | Merges vertices within `distance`, optionally in a region. Requires topology-change permission. |
| `dissolve_degenerate` · [3D](https://liamding.cc/mesh-repair-mcp/gallery/#dissolve-degenerate) | Removes duplicate or invalid faces and collapses degenerate edges within `distance`. |
| `smooth_region` · [3D](https://liamding.cc/mesh-repair-mcp/gallery/#rippled-dome) | Smooths selected vertices with bounded iterations and strength under shape-edit permission. |
| `decimate` · [3D](https://liamding.cc/mesh-repair-mcp/gallery/#bell-reduction) | Simplifies to `target_faces` or `ratio`. Requires decimation permission. Recheck shape and attributes. |
| `solidify` · [3D](https://liamding.cc/mesh-repair-mcp/gallery/#arch-thickness) | Gives a surface explicit `thickness` with optional `offset`. Requires solidification permission. |
| `remove_components` · [3D](https://liamding.cc/mesh-repair-mcp/gallery/#detached-fragments) | Removes only explicitly selected `component_indices`. Requires component-removal permission. |
| `repair_non_manifold` · [3D](https://liamding.cc/mesh-repair-mcp/gallery/#shared-edge) | Splits non-manifold edge/fan connectivity into patches. Inspect the new open boundaries. |
| `delete_faces` · [3D](https://liamding.cc/mesh-repair-mcp/gallery/#delete-faces) | Removes the selected triangles. Optionally removes the vertices they leave unused. |
| `split_edges` · [3D](https://liamding.cc/mesh-repair-mcp/gallery/#split-edges) | Subdivides selected edges at their midpoints. |
| `collapse_edges` · [3D](https://liamding.cc/mesh-repair-mcp/gallery/#collapse-edges) | Collapses explicitly indexed edges, optionally limited by `max_length`. |
| `flip_edges` · [3D](https://liamding.cc/mesh-repair-mcp/gallery/#flip-edges) | Flips selected interior edges when the local topology allows it. |
| `bisect_plane` · [3D](https://liamding.cc/mesh-repair-mcp/gallery/#gear-section) | Cuts on an explicit plane. May remove one side and leaves the cut uncapped. |
| `bridge_boundaries` · [3D](https://liamding.cc/mesh-repair-mcp/gallery/#missing-collar) | Builds faces between two disjoint, ordered complete loops of equal length. |
| `stitch_boundaries` · [3D](https://liamding.cc/mesh-repair-mcp/gallery/#hose-seam) | Welds two ordered complete loops of equal length within `max_distance`. Review pairing and `twist_offset`. |
| `fill_patch` · [3D](https://liamding.cc/mesh-repair-mcp/gallery/#fill-patch) | Fills one ordered complete boundary loop. Requires topology-change and hole-filling permissions. |
| `remesh_region` · [3D](https://liamding.cc/mesh-repair-mcp/gallery/#remesh-region) | Subdivides and smooths selected triangles with optional projection. Set `max_edge_edits` to enable limited interior collapses and quality-improving edge flips on planar patches (default 0, maximum 128). This pass protects the rim, sharp features and open boundaries. Requires topology-change and shape-edit permissions. |
| `project_to_reference` · [3D](https://liamding.cc/mesh-repair-mcp/gallery/#dented-panel) | Projects selected existing vertices toward an explicit local NPZ triangle reference subject to `max_distance` and optional `blend`. |
| `repair_thin_walls` · [3D](https://liamding.cc/mesh-repair-mcp/gallery/#repair-thin-walls) | Attempts local thickening within a displacement bound using sampled opposing surfaces. Inspect both local geometry and thickness coverage. |
| `cut_intersections` · [3D](https://liamding.cc/mesh-repair-mcp/gallery/#cut-intersections) | Splits non-coplanar crossings into per-sheet edges and propagates cut points to neighboring triangles on consistently wound, indexed manifold edges. The report lists each split edge and its incident faces. Ambiguous contacts, coplanar overlaps and incomplete searches are rejected. The crossing surfaces remain separate for subsequent repair. |

## Select a region or loop

Use `mesh_elements` to obtain current indices. Edge IDs refer to the lexicographically sorted unique undirected vertex pairs in that snapshot. Use complete `boundary_loops` records, check their `complete` field and pass the ordered vertices without repeating the first vertex. Pin edits to the observed `expected_version`. For region arguments, include the fingerprint and exactly one selector from `vertex_indices`, `face_indices`, `bounds` or `component`.

## Reading a result

Read the returned `event` and `result` after each edit. Constraints and a before-and-after inspection can reject a candidate. A batch can evaluate a multi-step edit as one transaction. Branches share the action budget and restoring a version retains the history.

For delivery, run `mesh_verify` on the reviewed revision. It examines shared-index intersections with floating-point tolerances and can check sampled surface deviation, normal differences, wall thickness and explicit bounds or closure. A finite sample or exhausted budget limits what that result supports. Report the geometry verdict, verification coverage and appearance review separately. [Cap one opening](tools.md#cap-one-opening) · [Read the delivery verdict](delivery.md)

## Orienting hollow models

The advanced `orient` action accepts `parameters.shell_mode` in NumPy, Blender, and the optional native adapter. All three use the same winding algorithm.

- `preserve_nested` is the default. It orients isolated closed shells outward. If two closed shells have overlapping or touching bounds, it preserves their authored winding when each shell is already consistent. It refuses inconsistent winding on these shells until the caller chooses a mode.
- `independent` treats each closed shell as its own solid and orients it outward. This suits an assembly of independent parts.
- `solid` treats nested closed shells as alternating material and air. An outer shell faces outward, a cavity wall inward, and a material island inside that cavity outward. The implementation establishes separation from disjoint bounds and strict containment inside convex enclosing shells. Touches, intersections, ambiguous overlapping bounds, open surfaces, unsupported concave enclosures and exhausted comparison budgets return an error. It uses floating-point plane tests.

The inward-component diagnostic counts negative signed volumes. An inward cavity wall contributes to that count. Check the intended material regions when reviewing a hollow asset. These modes preserve point positions and face indexing.
