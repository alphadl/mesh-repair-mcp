# Delivery evidence

Set `acceptance` when opening an advanced session to make its geometric requirements apply at export. This example asks for a closed solid with one component and a bounding box one unit long on each axis.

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

## Read the verdict

Call `mesh_finalize` with the session ID and the `expected_version` you inspected. Read `delivery.status` and, if it asks for review, `delivery.review_reasons` and `verification.checks`.

| `delivery.status` | What to do |
| --- | --- |
| `ready` | The fixed geometry checks passed and the repair diagnostics permit delivery. Export the reviewed revision. |
| `needs_review` | Check the reasons and search coverage. A sampled distance or thickness bound can leave uncertainty. Use `accept_needs_review: true` to export a review copy. |
| `failed` | A required check or the repair session failed. Repair the mesh or restore an earlier revision before exporting. |

The evidence record includes the backend, revision, original and current geometry fingerprints, tolerances and search budgets. Find it under `advanced/evidence/<session_id>/` in the unified workspace. Branching, restoring, switching backends or editing the mesh changes the session or revision used for the next evaluation.

Dimensions are the extents of the axis-aligned bounding box in the snapshot's coordinates. Only vertices referenced by faces contribute. Blender snapshots use object-local units and also record the object transform and scene scale. Review UVs, materials and printer settings separately when they matter. [Blender attribute checks](attribute-audit.md)

## Export the candidate

`mesh_session_export` and `blender_apply_candidate` recheck the contracted revision before writing it and return its evidence ID. The evidence describes the inspected geometry. Reopen a delivered file to check the result of format or scene conversion. Use `mesh_verify` for exploratory checks with different options. The original acceptance requirements stay in force.

Sessions opened without an `acceptance` object retain the v0.3 export rules. For those sessions `mesh_finalize` can record evidence using their profile's closure requirement and standard geometric checks. An explicit empty `acceptance: {}` opts into those checks at export.
