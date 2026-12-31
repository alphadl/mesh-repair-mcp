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

## Check the surface topology

For a single closed collar with one through-bore, use the following object as
`mesh_verify.options` for inspection or as `acceptance` when opening the session.

```json
{
  "require_closed": true,
  "expected_components": 1,
  "expected_genus": 1,
  "expected_euler_characteristic": 0
}
```

Read both measurements under `verification.metrics.topology`. Only requested
targets add checks. A mismatch fails verification. If the measurement is
undefined, the check is `unknown` and other failures still apply.

- `expected_euler_characteristic` accepts a signed integer. The verifier counts
  referenced vertices minus unique edges plus triangles on a manifold surface,
  including open surfaces. Duplicate or degenerate faces invalidate the count.
- `expected_genus` accepts a nonnegative integer. For closed orientable manifold
  surfaces the total genus is (2 × component count − Euler characteristic) / 2.
  An open or invalid component makes this measurement unavailable.

Use the intended result as the target. The damaged input may have a different
topology. Two blind recesses in the collar give genus 0, even with the same
outer dimensions. Genus alone cannot locate a particular bore or check its
diameter. Use [hole targets and pin clearance](cad.md#express-the-design-requirements) on supported plates. Winding and self-intersections are checked independently.

## Interpret surface samples

Each direction keeps its own `surface_samples` allowance (default 128). The
verifier orders triangles by coordinates while retaining winding and original
face IDs. It prioritizes changed vertices and triangles, both sides of sharp
edges (normal angle above 35°) and open boundaries alongside global probes.
Exact coordinate differences guide sampling, including after retriangulation.
The distance is still measured to the full target triangles.

Before sampling, the verifier checks whether the meshes contain exactly the
same oriented triangles, including their multiplicities. This proves zero
surface distance for identical arrays, vertex reindexing, face reordering and
cyclic rotation of triangle indices, and reports `exact_oriented_triangles`.
Unused vertices do not affect that surface proof. Winding changes, extra or
missing triangles and general retriangulation do not qualify. Topology,
self-intersection and every other requested acceptance check still run.

For nonidentical surfaces, the 95th percentile describes the selected probes.
Finite samples can miss defects, so a sampled bound with no detected violation
remains `unknown`. Equivalent subdivisions can change the probes. Reindexing
still changes the revision fingerprint used to guard edits.

## Export the candidate

`mesh_session_export` and `blender_apply_candidate` recheck the contracted revision before writing it and return its evidence ID. The evidence describes the inspected geometry. For formats other than STL, reopen the delivered file to check the result of format or scene conversion. Use `mesh_verify` for exploratory checks with different options. The original acceptance requirements stay in force.

Outside STL, sessions opened without an `acceptance` object retain the v0.3 export rules. For those sessions `mesh_finalize` can record evidence using their profile's closure requirement and standard geometric checks. An explicit empty `acceptance: {}` opts into those checks at export.

## STL import and export

STL stores triangle corners without vertex indices or units. Preview and advanced
geometry readers share indices only for exactly equal coordinates in the same
solid. They keep the original face order, winding and small gaps. Two distinct
vertices at identical coordinates within one solid cannot be distinguished.
Use NPZ when this distinction matters. Use the same units for coordinates,
dimensions and tolerances.

Ordinary `auto` sessions use this reader even when Blender is installed.
Choose `backend="blender"` for the native scene importer. The preview rejects
multiple ASCII solids and binary attributes. Advanced geometry import requires
`geometry_only=true` for these inputs and keeps each solid separately indexed.
This discards color and material channels.

For example, a part measuring 30 × 20 × 10 with one closed shell and no
through-holes can use the following `mesh_session_open` arguments.

```json
{
  "input_path": "/path/to/part.stl",
  "profile": "solid",
  "acceptance": {
    "expected_dimensions": [30, 20, 10],
    "dimension_tolerance": 0.001,
    "expected_components": 1,
    "expected_genus": 0
  }
}
```

For STL-to-STL repairs, the writer can switch to ASCII to preserve coordinates that float32 would change. See the [Auto readback fields](auto.md#scope-and-safeguards). Conversions from other formats still use binary STL.

Use `mesh_session_export` with the session ID, inspected version and a distinct
STL path. Binary STL rounds coordinates to float32. The writer reopens the
temporary file and checks triangle coordinates, shared vertices and winding.
Unused vertices are omitted. Session export repeats the original acceptance
checks on this geometry with the original reference. Without a contract, it
still checks topology, self-intersections and the profile's closure requirement.

A failed check leaves the destination untouched, even with `overwrite=true`
or `accept_needs_review=true`. Incomplete verification requires review.
A successful readback cannot clear an earlier review requirement.
The receipt's `evidence_id`, when present, identifies the session snapshot.
`readback.fingerprint` identifies the decoded geometry and may differ after
rounding or reindexing. Inspect `readback.checks` for the individual verdicts.
