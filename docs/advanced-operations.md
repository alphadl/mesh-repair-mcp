# Advanced geometry operations

An advanced session accepts **28 distinct operation names** across three backends. The operation is an argument to `mesh_apply` or an entry in `mesh_apply_batch`. On the MCP server, call `mesh_capabilities` with `{"backend": "blender"}` (or `"numpy"` or `"native"`) to obtain the available names and parameter schemas. `mesh_session_inspect` shows the active kernel and policy for an existing session.

| Backend | Operations registered | What it needs |
| --- | ---: | --- |
| NumPy | 3 | Python and NumPy, included in the base install. Its regular inspection reports self-intersection as unknown. |
| Blender | 26 | A usable Blender installation. Configure its executable for sessions or run the Blender backend inside Blender's Python. Ordinary inspection's BVH search excludes pairs with shared vertices. |
| Native | 8 | Compatible `pymeshutils` and MeshLib binaries for the same platform and Python ABI. The `native` extra installs MeshLib. Users must supply a compatible `pymeshutils` separately. |

Counts overlap. Blender and NumPy have runtime regressions. Native registration and contract checks do not establish native execution on machines lacking compatible binaries.

## Cleaning, shells and reconstruction

| Operation | Backend | Intended effect and limits |
| --- | --- | --- |
| `clean` | NumPy, Blender, native | Removes duplicate or degenerate faces and unused vertices, and can merge exactly coincident vertices. This advanced operation can join coincident seams. |
| `orient` | NumPy, Blender, native | Reconciles face winding. Choose a closed-shell policy for intentional cavities and independent parts as described below. |
| `fill_holes` | Blender, native | Fills boundaries under `allow_fill_holes`. Blender can filter by loop size and region. Native fills all loops and accepts only `max_edges: 0`. |
| `fix_self_intersections` | Blender, native | Attempts a repair. Blender uses local smoothing around detected intersections and may soften detail. Native uses its kernel on cleaned, manifold, orientable input. |
| `voxel_remesh` | Blender, native | Reconstructs geometry under `allow_voxel_remesh`. Blender takes `voxel_size`. Native takes `max_voxel_num`. Thin walls, detail and cavities require inspection. |
| `union_components` | Blender, native | Boolean union under `allow_union`. Closed, suitable operands are required. Review whether distinct parts should be fused. |
| `remove_nested_shells` | Native | Extracts the outer components of suitable closed shells under `allow_component_removal`. This can remove legitimate internal walls. |
| `collapse_short_edges` | Native | Collapses edges below a length threshold in input units across the mesh. |
| `remove_loose_geometry` | NumPy, Blender | Removes unreferenced vertices while retaining coincident, separately indexed vertices that are in use. The triangle representation has no separate wire-edge channel. |

## Local edits, boundaries and shape

Each operation below uses the Blender backend. Lengths are in mesh coordinates. Choose an advanced session policy when opening the asset. `surface` is the default, `solid` requires closure and permits hole filling, and `aigc` additionally permits voxel remeshing. Other destructive actions have their own permissions.

| Operation | Controls and scope |
| --- | --- |
| `weld_vertices` | Merges vertices within `distance`, optionally in a region. Requires topology-change permission. |
| `dissolve_degenerate` | Removes duplicate or invalid faces and collapses degenerate edges within `distance`. |
| `smooth_region` | Smooths selected vertices with bounded iterations and strength under shape-edit permission. |
| `decimate` | Simplifies to `target_faces` or `ratio`. Requires decimation permission. Recheck shape and attributes. |
| `solidify` | Gives a surface explicit `thickness` with optional `offset`. Requires solidification permission. |
| `remove_components` | Removes only explicitly selected `component_indices`. Requires component-removal permission. |
| `repair_non_manifold` | Splits non-manifold edge/fan connectivity into patches. Inspect the new open boundaries. |
| `delete_faces` | Removes the selected triangles. Optionally removes the vertices they leave unused. |
| `split_edges` | Subdivides selected edges at their midpoints. |
| `collapse_edges` | Collapses explicitly indexed edges, optionally limited by `max_length`. |
| `flip_edges` | Flips selected interior edges when the local topology allows it. |
| `bisect_plane` | Cuts on an explicit plane. May remove one side and leaves the cut uncapped. |
| `bridge_boundaries` | Builds faces between two disjoint, ordered complete loops of equal length. |
| `stitch_boundaries` | Welds two ordered complete loops of equal length within `max_distance`. Review pairing and `twist_offset`. |
| `fill_patch` | Fills one ordered complete boundary loop. Requires topology-change and hole-filling permissions. |
| `remesh_region` | Refines selected triangles with subdivision, constrained smoothing and optional projection. Set `max_edge_edits` (default 0, maximum 128) to collapse legal short interior edges and flip edges that improve the lower of the two triangle quality scores on planar patches. The edit report records compacted vertex indices. Region rims, sharp features and open boundaries are protected during this pass. Requires topology-change and shape-edit permissions. |
| `project_to_reference` | Projects selected existing vertices toward an explicit local NPZ triangle reference subject to `max_distance` and optional `blend`. |
| `repair_thin_walls` | Attempts local thickening within a displacement bound using sampled opposing surfaces. Inspect both local geometry and thickness coverage. |
| `cut_intersections` | Splits non-coplanar crossings into per-sheet edges and propagates cut points to neighboring triangles on consistently wound, indexed manifold edges. The report lists each split edge and its incident faces. Ambiguous contacts, coplanar overlaps and incomplete searches are rejected. The crossing surfaces remain separate for subsequent repair. |

Use `mesh_elements` to obtain current indices. Edge IDs refer to the lexicographically sorted unique undirected vertex pairs in that snapshot. Use complete `boundary_loops` records, check their `complete` field and pass the ordered vertices without repeating the first vertex. Pin edits to the observed `expected_version`. For region arguments, include the fingerprint and exactly one selector from `vertex_indices`, `face_indices`, `bounds` or `component`.

## Reading a result

Read the returned `event` and `result` after each edit. Constraints and a before-and-after inspection can reject a candidate. A batch can evaluate a multi-step edit as one transaction. Branches share the action budget and restoring a version retains the history.

For delivery, run `mesh_verify` on the reviewed revision. It examines shared-index intersections with floating-point tolerances and can check sampled surface deviation, normal differences, wall thickness and explicit bounds or closure. A finite sample or exhausted budget limits what that result supports. Report the geometry verdict, verification coverage and appearance review separately. See the [complete workflow](tools.md#cap-one-opening).


## Orienting hollow models

The advanced `orient` action accepts `parameters.shell_mode` in NumPy, Blender, and the optional native adapter. All three use the same winding algorithm.

- `preserve_nested` is the default. It orients isolated closed shells outward. If two closed shells have overlapping or touching bounds, it preserves their authored winding when each shell is already consistent. It refuses inconsistent winding on these shells until the caller chooses a mode.
- `independent` treats each closed shell as its own solid and orients it outward. This suits an assembly of independent parts.
- `solid` treats nested closed shells as alternating material and air. An outer shell faces outward, a cavity wall inward, and a material island inside that cavity outward. The implementation establishes separation from disjoint bounds and strict containment inside convex enclosing shells. Touches, intersections, ambiguous overlapping bounds, open surfaces, unsupported concave enclosures and exhausted comparison budgets return an error. It uses floating-point plane tests.

The inward-component diagnostic counts negative signed volumes. An inward cavity wall contributes to that count. Check the intended material regions when reviewing a hollow asset. These modes preserve point positions and face indexing.
