---
name: check-cad
description: Check a local STL or NPZ export against CAD requirements, diagnose wrong hole spacing or mesh defects, and verify a requested repair. Use after exporting from tools such as OpenSCAD, build123d or CadQuery.
---

# Check a CAD export

Start with the exported mesh. If the user asks only for inspection, stop after
reporting the result. Keep their original mesh and requirements intact.

For a short English or Chinese plate drawing, call `mesh_check` with
`requirements` alone before inspecting geometry. Clarify `needs_review`.
Keep the returned plan and ID with the caller. Use `plan` and
`expected_plan_id` on every export. Never derive target values from
the output. If the user requested CAD correction, apply only confirmed
source changes from `cad_corrections` to a new revision in the CAD client,
export and recheck once. If it still fails, report the discrepancy.

## Inspect

1. Resolve all input, reference, contract and output paths against the user's
   CAD project. Pass **absolute paths** to the tools. The server may start in
   another directory with a different file of the same name. If several
   exports match, clarify which to use.
2. Read the specified requirements JSON and pass its object as `acceptance`.
   For a verbal requirement, use only the stated values and tolerances.
   STL has no unit metadata. Confirm consistent units before comparing sizes.
   Without a contract, check topology and identify untested design requirements.
   Never infer a target dimension from the part under test.
3. Call `mesh_check` with `input_path`. Use the default solid profile for a
   closed part. Use `surface` only for an intentionally open surface. For
   deviation checks pass a separate trusted `reference_path`. Confirm that
   the returned `input_path` matches the intended export.

Report the file, verdict, target, measurement and tolerance where available.
For example, for a 40 ± 0.05 mm requirement and 40.50 mm measured spacing,
report a +0.50 mm error, 0.45 mm beyond the upper limit. A closed mesh can
still have this error.

- `ready` covers the declared checks only. Do not certify printability or fit.
- For `failed`, inspect `failed_checks` and the corresponding `checks` entries.
  For a missing, misplaced or undersized hole, identify the CAD parameter to
  revisit. If authorized, correct the source, export a fresh mesh and repeat
  the original check. Do not fill design openings or relax the contract.
- For `needs_review`, explain `unknown_checks`, `review_reasons` and limits in
  `coverage`. For a tool error, resolve the input or configuration issue.
  In both cases block delivery.

## Repair only when requested

If `mesh_check` offers `repair_option`, confirm that its tool is `mesh_fix`
and its arguments preserve the authorized path, profile and contract. Never
drop a drawing plan or reference to make an operation available.

For a mesh defect suitable for cleanup or face orientation, call `mesh_fix`
with the same `input_path`, `profile` and `acceptance`. Its baseline is the
input mesh. If an external reference is required, do not substitute this
baseline for that reference or claim the external check passed.

Pass the returned `session_ids` to `mesh_compare`. Find the candidate by the
`session_id` from `mesh_fix`. Review changes against the original and require
the candidate's `delivery_status` to be `ready`, regardless of rank. Stop if
the version changed, any requirement is unresolved or the edit is unsuitable.

For an authorized export, call `mesh_deliver` with that candidate's
`session_id`, its reviewed `version` as `expected_version` and a fresh
`output_path` ending in `.stl` or `.npz`. Check the receipt and STL readback
before reporting success. Give the user the new path and any remaining limits.
