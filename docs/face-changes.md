# Trace an edit back to the original triangle

Open [the bracket report](https://liamding.cc/mesh-repair-mcp/auto/bracket-en.html) or the [中文报告](https://liamding.cc/mesh-repair-mcp/auto/bracket-zh.html). In this sample 40 faces reverse winding and source face 480 duplicates face 0. The vertices on the retained surfaces move zero model units. Download the [41 rows](https://liamding.cc/mesh-repair-mcp/auto/bracket-faces.csv) for the full comparison.

## Choose the report

| Workflow | Where to look | Compared geometry |
| --- | --- | --- |
| Auto for STL, geometry NPZ or plain triangle OBJ | `face_changes` in report.json and the HTML table | Original versus reopened output, or the explicitly withheld candidate |
| GLB review and conservative index repair | `candidate.face_changes` | Original and reopened primitive, keyed by file SHA-256, node, mesh and primitive |
| Python repair session | `session.result().face_changes` or `session.face_changes(offset=24)` | Opened geometry versus the current accepted snapshot |
| Full MCP session | `mesh_session_inspect` | Same cumulative comparison, including after restoring a version |

All IDs are zero-based. A face ID belongs to its own decoded triangle stream. A source ID from a GLB edit belongs to its primitive. A strict intersection pair belongs to the flattened scene being verified. An STL face ID is a facet ordinal. A vertex ID refers to the decoded mesh, which can merge repeated STL positions. A reordered or triangulated import can have different IDs from the original authoring application.

Auto leaves `face_changes` null when no candidate is available. A withheld candidate has no verified export. A GLB audit without a saved candidate has no candidate table. Inspect the delivery status separately. The presence of a report never authorizes delivery.

## Follow the IDs

A removed face has no new ordinal. For a duplicate, the retained face has both a source and candidate ID. A newly added triangle has no original ID. A winding reversal changes orientation without moving any vertex. A face that moved and flipped appears once with `winding_reversed=true`. Check `moved_vertices` on a moved row for the original and final position and Euclidean displacement of each moved corner. Distances use input units.

The GLB writer edits indices only. Reopening checks attribute bytes, positions and retained triangle order. Auto matches the exact three positions independent of cyclic order, winding and vertex renumbering. Equal triangles are paired by occurrence in file order, matching cleanup's first survivor rule. This includes coincident triangles in the geometry-only workflow. See [GLB review](glb.md) for its stricter oriented-index rules.

In a session, matched vertex IDs allow measurement even when a shift is inside the configured tolerance. For a hole fill with an unchanged index prefix, the cap has its own new IDs and the pre-existing faces still show movement. If a topology change destroys correspondence, unmatched triangles appear as removals and additions. With `coverage=partial_motion`, global movement is unknown and `max_displacement` is null. `motion_scope=retained_triangles` limits measurements to matched surfaces. Unreferenced vertices and appearance changes are outside that comparison. A rejected operation leaves the current snapshot intact.

## Read more than 24 changes

Auto and GLB reports include up to 24 rows inline. If more changed, keep the sibling `face_changes.csv` alongside the HTML. Compare its SHA-256 to `csv_sha256` before consuming it. The CSV contains every change, including the preview rows. MCP clients can request another page from the same persistent session by passing the previous `face_changes.next_offset` as `face_offset`. Stop at null. If the version or fingerprint changes, restart at offset zero.

```json
{"name":"mesh_session_inspect","arguments":{"session_id":"YOUR_SESSION","locate":false,"face_offset":24}}
```

A sampled distance in a repair guard and a displacement tied to a known vertex answer different questions. Filling an opening adds surface area even when no existing triangle moves. Check both before relying on a dimension or terminal edge downstream.
