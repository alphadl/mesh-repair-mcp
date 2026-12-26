---
name: verify-mesh
description: Check a local STL against drawing tolerances, diagnose hole spacing errors and verify a requested mesh repair. Use when reviewing a CAD export or preparing a repaired copy.
---

# Verify an exported mesh

1. Resolve the selected file in the user's project. Pass absolute paths to the
   tools. Clarify ambiguous filenames and units. STL does not record units.
2. Call `mesh_check` with `input_path`. Pass a supplied requirements JSON
   object as `acceptance`. Keep the same requirements and profile for every
   check. Never infer a target from the mesh. Without requirements, identify
   untested dimensions. Use the default solid profile for closed parts.
   For `expected_hole_spacing`, supply exactly two `expected_holes`. Ask for
   missing drawing centers, diameters or tolerances before checking spacing.
3. Report the checked path, verdict, measurements and limits. Stop here for
   an inspection. For a requested report, use `mesh_auto_repair` in
   `inspect` mode and link the returned HTML and JSON files.

For a 40 ± 0.05 mm requirement, 40.08 mm is 0.03 mm over the upper limit.
Send dimensional errors back to CAD. Do not fill design openings, change
dimensions or relax tolerances. A `ready` verdict covers only the checks run.
Block delivery on errors, `needs_review` or unresolved requirements.

## Review a requested repair

For a requested one-file cleanup or winding correction with a report, use
`mesh_auto_repair` with the same absolute path, profile and requirements.
Check any `repair_option` against the user's request before using it. For a
new copy require `ready`, `export_verified=true` and an `output_path`.
Keep healthy originals intact. If a separate reference is required, the
automatic workflow cannot establish that external check.

For staged comparison of cleanup or face orientation, call `mesh_fix` on
the same input with the same profile and acceptance criteria.
Pass its `session_ids` to `mesh_compare` and review the candidate against
the original. Match its `session_id` and require `delivery_status` to be
`ready` regardless of rank. If a separate reference is required, verify
against that reference before claiming compliance.

Only for an authorized export, call `mesh_deliver` with the candidate's
`session_id`, reviewed `version` as `expected_version` and an unused
`output_path` ending in `.stl`. Preserve the original. Check the receipt
and STL readback before reporting the new path and remaining limits.
