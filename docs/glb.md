# Inspect a generated GLB before welding

A boundary in a triangle index buffer can come from a UV chart, a hard normal,
a material change, a separate object or an actual opening. Check the original
and grouped views before deciding what to edit.

## Start with a textured sample

```sh
mesh-repair glb-demo --out glb-demo
```

Open `glb-demo/review/report.html` to inspect the included
`glb-demo/textured.glb` example. Use a fresh output directory.

## Recover a closed geometry copy

If the same surface is split along UV charts or hard normals, request two separate files. Start with `glb-demo/seam.glb` from the command above.

```sh
mesh-repair glb glb-demo/seam.glb --geometry-copy --out-dir pair
```

Use a fresh local output directory. The original stays untouched. Open `pair/report.html` or read `pair/report.json`. The top-level `status` and `delivery_status` still describe the input. The copy has its own verdict.

| Output | Intended use | Checks |
| --- | --- | --- |
| `render.glb` | View with materials and textures | Original indices, vertex attributes including UVs, materials and embedded image bytes. A ready pair adds an optional `EXT_mesh_manifold` map for compatible readers. |
| `geometry.glb` | Use the closed surface in geometry software | Positions and indices only. Every oriented triangle corner stays in place. Readback checks closure, winding, duplicate and degenerate faces, vertex links and self-intersections. |

For the GLB or Full MCP profile, call `mesh_glb_audit` with absolute paths.

```json
{
  "input_path": "/data/asset.glb",
  "out_dir": "/data/pair",
  "geometry_copy": true
}
```

Require `geometry_copy.status == "ready"` and use `geometry_copy.geometry_path`. Otherwise inspect `geometry_copy.blockers`. A `render_path` alone never authorizes geometry use. The CLI exits 0 for a ready pair, 1 when geometry is withheld and 2 on a command error. Use this option separately from `--review`, `--strict` and `--repair`. Default inspection is read-only.

**Scope.** One static scene, one opaque indexed triangle primitive, one mesh instance and no reflected transform. The [review scope](#make-an-index-cleanup-copy-for-review) also restricts extensions. An indexed boundary must exist. Every boundary needs a unique opposing edge with exactly coincident positions and a UV or normal split. The mapping must follow from these pairs alone. Grouping must leave a closed surface with clean vertex links. A real hole, ambiguous match, unsupported asset, confirmed self-intersection or incomplete final search prevents geometry output. No snapping, face deletion or hole filling occurs. A ready copy certifies the listed numerical checks only. Verify appearance, clearances, wall thickness and manufacturing requirements independently.

**Optional image correction.** Install the extra in the environment running the tool and opt in explicitly.

```sh
python -m pip install 'mesh-repair-mcp[textures]==0.14.1'
mesh-repair glb model.glb --geometry-copy --fix-image-types --out-dir corrected
```

For MCP, add `"fix_image_types": true` to the call above. This requires `geometry_copy`. For supported mismatches the tool fully decodes the embedded JPEG or PNG and corrects its declaration without re-encoding the image. A successful correction can produce a render-only copy when geometry is blocked. The extension is only added for a verified pair.

[Explore 100 original files](https://liamding.cc/mesh-repair-mcp/seams/) · [Reproduce the Blender comparisons](../benchmarks/generated/README.md#seam-reconstruction-in-013)

## Repair local crossings

For a one-step request, [Auto](auto.md#static-glb-files) accepts `mesh-repair auto model.glb --untangle` or `mesh_auto_repair` with `untangle=true`. The dedicated GLB workflow below exposes the pair verdict separately. Both use the same solver and shape limits.

A verified seam map can still leave the surface intersecting itself. Add `--untangle` to allow bounded local position edits on a separate copy. Run the following example in a fresh directory.

```sh
python -m pip install 'mesh-repair-mcp[untangle]==0.14.1'
mesh-repair glb-demo --out local-demo
mesh-repair glb local-demo/crossing.glb --geometry-copy --untangle --out-dir checked
```

Open `checked/report.html`. The sample has three crossing pairs. Compare it with a second run without `--untangle` in a different output directory. The source file stays untouched.

For a GLB-only MCP server, use `uvx --from 'mesh-repair-mcp[untangle]==0.14.1' mesh-repair-mcp --glb` or install the extra in the server's Python environment. Call `mesh_glb_audit` with absolute paths.

```json
{
  "input_path": "/data/asset.glb",
  "out_dir": "/data/checked",
  "geometry_copy": true,
  "untangle": true
}
```

Add `fix_image_types=true` for supported image declaration mismatches. The extra includes Pillow. The default audit, Auto and seam-only commands never request local position edits. Use this mode separately from `review`, `repair` and `strict`.

### Read the copy verdict

| `geometry_copy.status` | What to do |
| --- | --- |
| `ready` | Use `geometry_path` for the closed geometry. Use `render_path` for the textured surface. Review appearance separately. |
| `needs_review` with `review_geometry_path` | Both files passed the geometry checks but a local shape limit was exceeded. Inspect `review-geometry.glb` and `review-render.glb` manually. The normal delivery paths are empty. |
| Other outcomes | Check `blockers` and `untangle.reason`. An image correction alone may still create a render copy. No repaired geometry is authorized. |

The CLI exits 0 for a ready pair, 1 for a withheld or review-only result and 2 for a command error. The outer report describes the original. The copy's `verification.status` describes its geometric checks alone. Always use `geometry_copy.status` as the final gate. The `readback` compares the two copies with each other. To measure change from the source, read `geometry_copy.untangle.metrics`.

### What the solver checks

1. Verify the input as one opaque indexed static triangle primitive. Check split boundaries and closed oriented vertex links. Already closed indexed meshes can also enter this mode. Only attempt a move after a complete search identifies ordinary crossings or crossings at a shared vertex. Incomplete searches, coplanar contacts and ambiguous matches are withheld. Position edits require an identity transform and no authored normal or tangent attributes.
2. Group identical coordinates and move each UV split together. Search for local positions using signed tetrahedron volumes and a constrained optimizer. The solver tries at most 320 fits across at most 100,000 faces and 128 reported pairs, with at most 16 movable vertices per local fit. Dense patches can stop earlier. A failed step withholds the proposed repair.
3. After float32 rounding, compare all affected faces, including neighbors. Each vertex may move at most 0.1% of the original used-vertex bounding-box diagonal. The geometric normal of each face may turn at most 30°. The two principal stretches of its local map must each lie in [0.80, 1.25]. Flipped faces, degenerate geometry or an unresolved crossing invalidate the repair. `over_limit_examples` lists up to 24 zero-based face indices in original order.
4. Check the complete proposed surface with libigl/CGAL. Reopen the closed copy and independently check topology, vertex links, triangle order and self-intersections with the package's NumPy detector. Read back render indices, UVs, materials, embedded image bytes and the optional manifold mapping. Only positions change among vertex attributes. No triangles are deleted or remeshed.

These limits are conservative workflow choices. Viewport appearance, clearances and manufacturing tolerances still need their own checks. Read the [37-file replay](../benchmarks/generated/untangle.md) and [optional dependency notes](dependencies.md#local-glb-crossing-repair).

## Run a local inspection

The base Python package includes this command. No Blender process, external
viewer, model download or network service is required.

```sh
mesh-repair glb model.glb --out-dir inspection --json
mesh-repair glb model.glb --out-dir inspection-zh --lang zh
```

Open `report.html` locally. Its three projections overlay sampled source
boundary edges in teal, original over-incident edges in purple and over-incident
edges after grouping in orange. The background shows up to 1,600 triangles.
Each overlay shows up to 360 edges or vertices per class. For exact grouping,
green rings mark sites affected only before grouping, amber rings mark sites
affected in both views and red rings mark new defects. When a view is
incomplete, only the available raw markers appear. Use the counts and the indexed edge
examples in `report.json` to investigate the affected area. The HTML contains
sampled shape information. The JSON includes absolute paths and coordinates.
Check both before sharing them.

The tool uses a fresh directory for every run. Omit `--out-dir` to choose the
next free sibling named `model-review`, `model-review-2` and so on. Paths with
symlinks and pre-existing output directories are refused.

In Python, call the same evaluator directly.

```python
from mesh_repair_advanced.glb import run_glb

report = run_glb("model.glb", "review")
print(report["indexed"], report["positions"], report["risks"])
```

For a single MCP tool, run `mesh-repair setup codex --mode glb`. Full mode also
includes `mesh_glb_audit`. Supply absolute local paths in either mode.

```json
{
  "name": "mesh_glb_audit",
  "arguments": {
    "input_path": "/project/model.glb",
    "out_dir": "/project/inspection",
    "repair": false,
    "lang": "en"
  }
}
```

## Interpret the measurements

- `indexed` counts triangles by their render indices, keeping each primitive
  instance separate. The reader applies the selected scene's node transforms.
  It uses scene 0 when a default scene is absent.
- `positions` groups exactly equal world coordinates across the entire selected
  scene, including separate nodes. No distance tolerance is used. This
  simulation never modifies the asset. A reduction in boundaries combined
  with an increase in `nonmanifold` edges is a reason to avoid global welding.
  See the [100-file audit](../benchmarks/generated/README.md).
- Both views count duplicate triangles independently of winding. Edge
  incidence excludes zero-area faces and includes duplicates. `nonmanifold`
  counts edges incident to more than two faces. `winding` counts two-face
  edges traversed in the same direction.
- `indexed.nonmanifold_vertices` and `positions.nonmanifold_vertices` count
  vertices whose incident triangles do not form one fan. One connected cycle
  (interior) or path (regular open boundary) is valid. A branch or multiple
  components count once per affected vertex. Links use the same nonzero-area
  faces and duplicate multiplicity as edge incidence, regardless of winding.
  Unreferenced vertices are ignored. A doubled triangle remains a separate
  duplicate defect even if the link multigraph has degree two.
- Each view reports `vertex_links.status` as `complete` or `incomplete`.
  Above 4,000,000 nonzero-area triangles, on link workspace exhaustion or
  after 64 unresolved union rounds, the count is null and `reason` identifies
  the limit. An incomplete view blocks closed delivery and review copies.
  `not_checked` distinguishes these from the separate `strict_vertex_links`
  check performed only on eligible closed geometry.
- `regions.indexed_nonmanifold_vertices` and
  `regions.positions_nonmanifold_vertices` include up to 24 zero-based IDs
  and world XYZ examples per view. Indexed IDs follow scene traversal.
  Grouped IDs follow lexicographic XYZ order and are not source indices.
- `introduced_nonmanifold_vertices` counts bad position groups for which no
  source ID was bad. `introduced_without_overfull_edge` counts the subset
  with disconnected fans and no incident edge used more than twice.
  Both are null if either view is incomplete. See the
  [100-file recount](../benchmarks/generated/README.md#vertex-links).
- `seams` samples up to 1,024 groups of exactly two matching boundary edges.
  UV and normal differences compare like-typed stored values at the aligned
  endpoints. Distinct materials, primitives and nodes are recorded separately.
  The counts can overlap. These clues cannot establish the intended topology.
- When a mesh declares [EXT_mesh_manifold](https://github.com/KhronosGroup/glTF/blob/main/extensions/2.0/Vendor/EXT_mesh_manifold/README.md),
  the reader checks the declared mapping, exact positional equality and
  oriented edge incidence independently. See `manifold_mappings`. An invalid
  mapping raises an input error. Render-index boundaries remain visible.

| `status` | Default exit | Meaning |
|---|---:|---|
| `pass` | 0 | The scoped triangle, edge and vertex checks raised no flags. |
| `repaired` | 0 | A new review copy passed the scoped readback checks. |
| `needs_review` | 1 | Inspect boundaries, coincident positions or reflected nodes before proceeding. |
| `failed` | 1 | Indexed defects remain and no candidate was produced. |
| `error` | 2 | Input, file handling or readback failed. |

## Track local changes

A smaller count can hide a new failure. In [file 061](100-models.md#vertex-links),
the indexed count fell from 126 to one after exact grouping. All 126 affected
locations dropped out and the remaining one was new.

Read `vertex_changes.grouping` for the simulation. All defective indexed IDs
at one exact XYZ location contribute just once. A site with at least one
defective source ID is already affected. The counts describe locations in
the two views, without claiming the grouping repaired the file.

| Field | Meaning |
|---|---|
| `resolved_defects` | Affected only before |
| `persistent_defects` | Affected at the same ID or location in both sets |
| `introduced_defects` | Affected only after |
| `verification_coverage` | `complete` or `incomplete` for this comparison |
| `unmatched_regions` | Zero under the verified exact mapping, null for incomplete comparisons |
| `examples` | Up to 24 IDs per class in local JSON, omitted from the compact MCP response |

When a staged copy passes the identity checks, `vertex_changes.copy.indexed`
compares its vertex IDs to the source IDs. `vertex_changes.copy.positions`
compares XYZ groups to the source XYZ groups. IDs stay aligned because this
operation leaves all vertex arrays, transforms and ordering unchanged. No
nearest-neighbor matching is attempted. `copy` is null if no comparison ran.
A withheld copy can still have comparison evidence. Incomplete comparisons
use null counts. The checker uses the full ID sets before taking examples.

Even a single new non-manifold vertex in either view blocks a review copy,
including when the total stays constant or falls. Existing edge, face,
attribute and strict verification requirements still apply. This comparison
covers vertex manifoldness only. A persistent site could have changed its fan
structure and a change elsewhere may require additional checks.

## Make an index-cleanup copy for review

When a model must retain split UVs or existing open surfaces, explicitly request a
review copy. Choose a fresh output directory. Inspection alone never writes a mesh.

```sh
mesh-repair glb model.glb --review --out-dir review --json
```

For Python, pass `review=True` to `run_glb`. For MCP, pass `"review": true`
to `mesh_glb_audit`. An inspection may return a `review_option` containing a
suggested call. Check the user's intent and the paths before using it.
A suggestion is optional. It cannot override a strict requirement.

The tool drops exactly zero-area triangles in stored local POSITION coordinates
using a float64 cross product with no tolerance. For each oriented triple of
vertex IDs, it keeps the first occurrence in source order, counting cyclic
rotations as equal. Opposite winding stays intact. It never welds, fills holes,
changes winding or decodes and re-encodes textures. This opt-in path supports
the single-primitive layout described below, including validated
`EXT_texture_webp` on embedded textures. Other declared extensions block a copy.

The tool reopens the file and independently recomputes the permitted index
sequence. It compares attributes, binary payload and metadata and withholds
copies if boundary, non-manifold edge or vertex, winding, duplicate or degenerate counts grow
in either topology view. Counts cannot establish visual equivalence.
Inspect both the source and the saved result.

- `candidate.path` points to the new file. The report lists `removed_zero_area`,
  `removed_duplicates`, `residual_risks` and the reopened counts under
  `candidate.readback`. Existing warnings can include seams, opposite pairs,
  topology defects or inconsistent image metadata.
- If `candidate` is null, read `withheld_reason`. Never assume a missing copy
  means the source is suitable for delivery.
- The scoped CLI exit table above still applies. A successful review copy has
  `delivery_scope=index_cleanup_review` and `delivery_status=needs_review`.
  No review request returns `ready`. `--review --strict` is an error.
  `--review --repair` applies review semantics. To evaluate a saved file
  independently, run `mesh-repair glb review/candidate.glb --strict` and check
  the separate verdict.

## Trace a removed face

Every published `--review` or `--repair` copy includes `candidate.face_changes`
in the Python result, CLI JSON, MCP response and local `report.json`. Inspection
alone and withheld copies produce no removal log. The English and Chinese HTML
reports show the same sample. Blue outlines and center markers locate these
triangles in the three source views. Markers can overlap.

Use `source_sha256` and `candidate_sha256` to identify the exact files. The
`node_id`, `mesh_id` and `primitive_id` refer to their zero-based glTF array
positions. Each row uses the **original primitive** before any removal.

| Field | Meaning |
| --- | --- |
| `source_face_id` | Zero-based triangle ordinal. Its index triplet starts at element `3 * source_face_id` of the original index accessor. |
| `vertex_ids` | Original three vertex indices in winding order, stored as `v0`, `v1`, `v2` in the CSV. |
| `reason` | `zero_area` in review mode or `repeated_index` in conservative mode takes precedence over `duplicate`. |
| `retained_source_face_id` | For a duplicate, the first surviving original with the same oriented indices. Cyclic rotations match. Opposite winding stays distinct. |
| `retained_candidate_face_id` | That survivor's ordinal in the reopened copy. Both survivor IDs are null for other reasons and blank in CSV. |

`rows` lists the first 24 removals in source order. If `truncated` is true,
`csv_path` points to **all** removals including those first 24. Check
`csv_sha256` and keep `face_changes.csv` beside `report.html` for its local
download link. Otherwise all rows are inline and both CSV fields are null.
`removed_faces` and `removed_by_reason` always cover the full change.

`coverage=complete` means every index deletion was accounted for. Before
publishing, the reader reconstructs the allowed surviving sequence and checks
every index and vertex attribute against the saved copy. Every retained face
keeps its original vertex IDs. Its new ordinal is the original ordinal minus
the number of preceding removals. The copy adds no faces and moves no vertices,
so `added_faces`, `moved_vertices` and `max_displacement` are zero. Check
`delivery_status` separately for closed geometry.

## Require closed geometry in automation

```sh
mesh-repair glb model.glb --strict --out-dir verified --json
mesh-repair glb model.glb --strict --repair --out-dir checked-copy
```

The CLI shortcut `mesh-repair auto model.glb` requests strict verification and
index cleanup. Add `--inspect-only` to keep strict checks and skip cleanup.
CAD requirements do not apply to GLBs. For MCP use `mesh_glb_audit`.

In Python pass `strict=True` to `run_glb`. In MCP add `"strict": true` to
the arguments above. Require **`delivery_status == "ready"`** for this gate.
The original `status` always describes the scoped index checks and cleanup.
Two closed shells that cross can still have `status: pass`.

| `delivery_status` | Strict exit | Meaning |
|---|---:|---|
| `ready` | 0 | The source or reopened review copy cleared the strict geometry checks. |
| `needs_review` | 1 | Initial review flags, image signature mismatch, skipped checks or incomplete coverage prevent acceptance. |
| `failed` | 1 | Unresolved indexed defect, disconnected vertex link or confirmed intersection. |

Errors still exit 2. Without `--strict`, scoped exit codes stay unchanged and
delivery never reports `ready`. A newly detected indexed pinch now fails the
source check. A grouped-only pinch calls for review. On geometry that clears
the original edge gate with both link counts complete, strict verification
independently recounts disconnected rings at indexed vertices and checks the
entire selected scene for triangle intersections in world space, including
pairs from different instances. There is no position weld. When a repair is
attempted, the same gate runs on the reopened staged file before publication.
A blocked copy is withheld. Inspect `verification.target` and
`verification.sha256` to identify the checked bytes. Skipped verification
appears as `null` with outstanding checks in `not_checked`.

The floating-point search can take significantly more time and memory on
large scenes. See `verification.self_intersections` for tolerance, search
budgets and coverage. Only a completed `complete_float` search with zero
violations can pass. A limited search with no confirmed intersection returns
`unknown`. Confirmed violations still fail if the budget runs out.
This gate does not establish outward orientation, design intent, printability
or visual fidelity. Always review a copy in the target renderer. See
[asset evaluation](asset-evaluation.md) for additional geometry checks.

## Request a conservative copy

```sh
mesh-repair glb model.glb --out-dir cleanup --repair
```

The only permitted edits are dropping triangles with a repeated index and
removing redundant copies of an oriented index triple, including cyclic
rotations. Opposite winding, distinct collinear vertices, UV splits and
open boundaries are left for review. There is no automated welding or filling.

Cleanup requires one static, indexed, opaque primitive in a single mesh,
scene and mesh instance with no declared extensions or reflection. The
writer appends an index buffer and retains all original binary data. It
reopens the temporary GLB, compares the oriented triangle set independently,
checks the retained index order, every vertex attribute, the original binary
payload and unchanged metadata, and repeats both topology views. Any
remaining flag withholds the copy. A file system supporting hard links is
required for exclusive publication as `candidate.glb`.

Read `source_status`, `withheld_reason` and `candidate.readback`. A clean
source produces no redundant copy. A candidate retains the original image
data but the report cannot certify pixel equivalence under lighting,
materials, renderer defaults or deformation.

## Input scope

Use static GLB 2.0 triangle scenes with one embedded BIN chunk, float32
positions and dense render accessors. Interleaved vertex attributes and
non-indexed triangles are supported for inspection. The optional manifold
index accessor can use a sparse patch. No external resources are resolved.
Images may use embedded buffer views or base64 data URIs for PNG, JPEG, WebP
and KTX2. Texture source references can use `EXT_texture_webp` or
`KHR_texture_basisu`. The reader preserves image payloads without decoding their
pixels. `attributes.image_mime_mismatches` counts mismatches between the declared
type and the image signature separately from the topology status. Animation,
skins, morph targets, compressed geometry, GPU instancing and unknown required
extensions are unsupported. This reader checks the fields needed for its
measurements. Use a dedicated glTF validator for full format conformance.

The file limit is 256 MiB, with up to 16 MiB of JSON and up to eight million
vertices and eight million triangles across instances. Large scenes can still
require significant memory to sort edges and group positions.
