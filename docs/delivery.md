# Delivery evidence

For an advanced session, pin the geometric requirements when opening the asset. Here is a contract for a solid whose extents in snapshot coordinates should be one unit on each axis.

```json
{
  "name": "mesh_session_open",
  "arguments": {
    "input_path": "/absolute/path/to/part.npz",
    "backend": "numpy",
    "profile": "solid",
    "acceptance": {
      "expected_dimensions": [1, 1, 1],
      "dimension_tolerance": 0.0001,
      "expected_components": 1
    }
  }
}
```

Pass the returned session ID and current `expected_version` to `mesh_finalize`. Its evidence records the version, backend, current and original geometry fingerprints, tolerances, search budgets, verification coverage and delivery verdict. The evidence ID identifies a JSON record under `advanced/evidence/<session_id>/` in the unified workspace. Creating a branch, restoring a snapshot, switching a backend or committing an edit binds the next evaluation to a different session or revision.

- **Ready** means the fixed geometric checks passed and the remaining repair diagnostics permit delivery.
- **Needs review** covers incomplete evidence, including sampled global distance or thickness bounds and outstanding appearance review. A review export requires `accept_needs_review: true`.
- **Failed** records a violated requirement or failed edit. Repair the mesh or restore an earlier revision before exporting it through the contracted session.

Closing a surface and measuring its bounding box says little about aesthetics, UV layout, material behavior or printer settings. Treat those as separate requirements. Dimensions use the snapshot's own coordinate system and units. A geometric extent check measures the axis-aligned bounding box of the triangle surface in those coordinates. Unreferenced vertices do not contribute. For Blender object snapshots the evidence also records the object transform and scene scale. The numerical extents are in object-local units.

`mesh_verify` remains available for exploratory checks. Changing its options cannot change a session's contract. `mesh_session_export` and `blender_apply_candidate` re-evaluate a contracted revision before writing and return its evidence ID. The workspace export binds evidence to the inspected in-memory candidate. Scene and format conversions can affect representation, so reopen a delivered file when the output format or attributes affect your decision.

Sessions opened without an `acceptance` object retain the v0.3 export rules. For those sessions `mesh_finalize` can record evidence using their profile's closure requirement and standard geometric checks. An explicit empty `acceptance: {}` opts into those checks at export.
