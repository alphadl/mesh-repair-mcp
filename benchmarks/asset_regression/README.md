# Intent and public-asset regression tier

This offline suite supplements CAD-Verify-Bench with **16 bounded cases**:
five cases derived from two public assets and eleven synthetic cases. It calls
the existing `evaluate_manifest` implementation and then exercises Auto where
that workflow supports the task. The six-case smoke subset includes the public
Box model and both intent pairs. Python and NumPy suffice to run the shipped
geometry; `trimesh` is needed only to reproduce extraction from the source GLBs.

```sh
python benchmarks/asset_regression/run.py --out asset-regression
python benchmarks/asset_regression/run.py --smoke --out asset-smoke
```

Both commands require a new output directory. The exit code is zero only when
every declared verification and Auto expectation is met and all original,
reference and oracle bytes remain unchanged. A JSON report is written even
when a task expectation fails. Expected uncertainty is reported explicitly;
it does not count as a successful repair.

## Cases and independent intent

| Group | What is checked |
| --- | --- |
| Public Box | Preserve a healthy cube; restore an injected duplicate face and a reversed face; recognize a reordered/reindexed copy at zero deviation. |
| Public Avocado | Refuse an unmodified art asset when the task requires one closed mechanical solid. This is a scope mismatch, not a claim that the original art asset is broken. |
| Open surface / missing cap | The same triangle geometry is permitted as an open surface and rejected when closure is required. Auto must not invent a cap. |
| Separate parts / fragment | The same two components must be preserved when both are intended, and withheld when the drawing requires one part. |
| Cavity | Preserve the inward inner shell and require intent confirmation; do not flip it outward or remove it. |
| Units, crossings, near contact | Reject a scale mismatch and a shared-vertex crossing; retain uncertainty for ambiguous near-contact geometry. |
| Thickness and retessellation | Keep unsupported open-wall thickness and sampled comparison of different triangulations unknown. |

Each task's requirements and expected outcome are set before evaluation in
`case_specs()`. A complete manifest and separate `expectations.json` are written
before tools run. The evaluator uses input hashes and source labels without
changing its existing schema. The evaluator's verdict is checked against that
independent expectation; it is not used to generate the expectation.

Public Box is credited to Cesium under CC BY 4.0; Avocado is credited to
Microsoft under CC0. Read [asset notices](assets/NOTICE.md) and the machine-readable
[source pins](assets/sources.json). The Box repair faults are deliberately
injected. **This is not a collection of naturally occurring broken meshes and
does not estimate general repair accuracy.** No held-out generalization claim
is made: these public cases are regression fixtures available to developers.

## Metrics

`results.json` contains per-case decisions and separate synthetic/external
summaries. It reports false acceptance, healthy alteration, unexpected healthy
exports, `needs_review`, verification `unknown`, verified repair, input
preservation, errors, and P50/P95 elapsed seconds. Every rate includes its count
and denominator. False acceptance counts inappropriate `pass` verifier calls
and inappropriate `ready`/file-emitting Auto calls separately; its denominator
is those decisions, not the number of assets. Errors remain in case totals and
cannot count as correct refusals or repairs.

A repair counts only if Auto reports a verified export and an independent
oriented-triangle multiset comparison of the actual output matches the pristine
oracle. That comparison preserves exact coordinates, winding and multiplicity;
it allows index relabeling and face order changes. This is appropriate for
cleanup/orientation, not a score for arbitrary remeshing. Healthy alteration
also checks whether a review candidate changed. The cavity intentionally
remains `needs_review` until its winding intent is confirmed.

Elapsed times include a case's independent verification plus Auto/report work,
when applicable. They vary by machine and dependency versions. The result
records the installed package/NumPy versions and manifest hash. Full raw
verifier evidence is saved as `verification-local.json` and report JSON inside
`reviews/`; these contain local paths. Share `results.json`, not those raw files.

## Reproduce the public geometry extraction

Download the exact GLB URL listed in `assets/sources.json` into a local file.
The import script checks its source hash, performs the documented derivation
and requires the derived hash to match. It never overwrites the output.

```sh
python -m pip install '.[assets]'
python benchmarks/asset_regression/import_sources.py box Box.glb box-rebuilt.json
python benchmarks/asset_regression/import_sources.py avocado Avocado.glb avocado-rebuilt.json
```

To expand this tier, add licensed assets and fixed expectations. Real defects
collected independently of the repair rules and a separate held-out set remain
future evaluation work; label their origin separately from injected faults.
