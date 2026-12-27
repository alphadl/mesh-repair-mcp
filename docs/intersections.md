# Verify self-intersections on whole triangle meshes

The independent verifier checks whether a triangle pair intersects beyond its shared geometry. It works on the indexed mesh it receives. Renders, material boundaries and intended openings are outside this check. Two vertices in the same location can have different indices, so an unwelded seam can produce a contact. Investigate the original file before changing any indices.

## Inspect first

Since 0.10 the NumPy session inspector runs a bounded screen in the base installation. It allows 250,000 broad-phase comparisons and 4,096 scalar tests. Read `diagnostics.self_intersection_details` for the budget, coverage, reasons and up to eight face pairs. A confirmed intersection yields `true`, complete coverage with no hits yields `false`, and an inconclusive search without a confirmed hit yields `null`. Use the zero-based face IDs against the matching snapshot. The counts include only visited pairs if the search stopped. Use `mesh_verify` to check the actual delivery criteria with its own budget.

In Auto and `mesh_check`, read `intersections` next to the checks. Auto keeps input and candidate evidence separate. Strict GLB scales the broad-phase limit to 24 comparisons per triangle with a minimum of two million and a maximum of 64 million. The general verifier below retains its existing defaults. Near-plane crossing candidates are checked against unexpanded plane cuts. An unresolved disagreement cannot yield a clean result.

## Run a search

Use Python and the base installation to call the intersection kernel directly on arrays of positions and triangle indices.

```python
from mesh_repair_advanced.models import MeshData
from mesh_repair_advanced.verification import triangle_intersections

mesh = MeshData(vertices, faces)
result = triangle_intersections(mesh)
print(result["coverage"], result["violation_count_at_least"])
if result["budget_exhausted"]:
    print("Check the pair counts before increasing the search budgets.")
```

For an [asset manifest](asset-evaluation.md), supply the same pair limits under each case's `budget`. The manifest also runs topology checks. For an advanced session, pass them in the options of `mesh_verify`. Review `metrics.intersections` in the verification response.

| Control | Default | Maximum | Meaning |
| --- | ---: | ---: | --- |
| `max_broadphase_tests` | 2,000,000 | 200,000,000 | Individual face-box comparisons in the broad phase |
| `max_tests` | 200,000 | 2,000,000 | Pairs sent to the scalar triangle clipper |
| `max_pairs` | 200 | 10,000 | Contact records retained in the response |

The pair limits do not bound total CPU time or memory. Tree construction uses linear memory, and the number of potential pairs can grow quadratically for heavily overlapping geometry. Use a process deadline when running a collection. Increase limits deliberately. A different search order can reveal a different subset of defects when either search budget runs out.

## Interpret the evidence

- A nonzero `violation_count_at_least` fails the check even when the search ended early.
- With zero violations, only `coverage: complete_float` passes. A pass refers to the stated tolerance and floating-point algorithm. A degenerate face, inadequate numerical resolution, uncertain contact or incomplete search gives `limited` coverage and leaves the verdict unknown.
- `search_complete` means the search ran to completion. It can be true while the verdict is unknown. `budget_exhausted` identifies a comparison limit. A query error also prevents completion.
- `truncated` can mean either a stopped search or a complete search with too many records to return. Check `search_complete` and `candidate_count` separately.
- `broadphase_pairs_examined` counts individual face-box comparisons. `internal_box_tests` counts tree traversal separately. `fast_rejections` counts pairs resolved by geometric separation tests. `tested_pairs` counts scalar clipping calls.

## Algorithm and limits

The verifier uses a float64 hierarchy for meshes with at least 256 triangles. Morton codes order triangle-box centers for spatial locality. The actual bounds retain their full float64 coordinates. The self-query descends through overlapping nodes and visits the upper triangle of the pair matrix in bounded batches. NumPy executes the batch operations. Small inputs retain the sweep or Blender BVH path.

Sharing a vertex or edge alone never eliminates a pair. For a single shared vertex, a separating plane through that point must put the other two corners of each face strictly on opposite sides. For a shared edge, the verifier tests the projected rays of the remaining corners and the distance from the other triangle's plane. For independent triangles, a resolved gap on a projection axis can prove separation. Unresolved pairs go through the scalar clipper, including shared-vertex crossings, coplanar overlaps and duplicate faces. The tests include a 32,768-triangle planar grid, translated contact fixtures, randomized crossings and a brute-force comparison of the index with all box pairs.

## What can clear a review in 0.11

When all possible pairs would exceed the face-box budget, the indexed search first tests a leaf against the box enclosing both opposite siblings. A gap beyond the same tolerance rules out both pairs. Overlap still requires descent. The extra comparisons appear as `leaf_parent_tests` within `internal_box_tests` and stop at four times the face-box budget. The remaining pairs follow the ordinary search. A distant unused vertex no longer limits the resolution of unrelated triangles. Every referenced coordinate still participates in the precision check.

The following checks used the same geometry, tolerance and face-box limit on both versions. The [closed collar](../examples/meshes/repair-gallery/missing-collar/after.obj) was checked for closure, one component and genus one. The denser case split each triangle into four at its edge midpoints, sharing a single new vertex per edge, for four rounds. The [Avocado geometry](../benchmarks/asset_regression/assets/NOTICE.md) is a control for preserving findings on a public asset.

| Geometry | Face-box limit | 0.10 intersection check | 0.11 intersection check |
| --- | ---: | --- | --- |
| Collar, 576 faces | 500 | Unknown | Unknown |
| Same collar | 6,000 | Unknown | Pass |
| Refined collar, 147,456 faces | 2,000,000 | Unknown | Pass |
| Avocado, 682 faces | 6,000 | Fail, 53 violations found | Fail, 84 violations found |
| Same Avocado | 2,000,000 | Fail, 84 violations found | Fail, 84 violations found |

On the refined collar, the search completed in 1,288,062 face-box comparisons. Internal box tests rose from 2,547,526 to 4,590,510. Greater coverage can take more time. These examples measure intersection coverage only. Unresolved contacts, inadequate precision and incomplete searches still block acceptance. To reproduce the smaller cases and compare all Avocado witness pairs with the full search, run `python -m unittest discover -s tests -p 'test_intersection_coverage.py'` in an installed checkout.

### Engineering exports under a constrained budget

We inspected ten unmodified Open CASCADE example STLs. With the default solid checks, 0.10 and 0.11 agreed on all ten files. Four were ready and six failed inspection. Running Auto without a reference left the four ready files alone, repaired [the propeller](blender-user-asset.md#open-cascade-propeller) and withheld the other five on both versions.

We selected the four that passed inspection for a controlled comparison. For each original file, we set `max_broadphase_tests` to ten times its triangle count on both versions. This deliberately tight limit exposes budget exhaustion. It does not estimate the review rate for users at default settings.

| Open CASCADE example | Faces | 0.10 | 0.11 | Face-box tests in 0.11 |
| --- | ---: | --- | --- | ---: |
| shape.stl | 494 | needs_review | ready | 4,206 |
| sh1.stl | 3,290 | needs_review | ready | 32,410 |
| sh2.stl | 7,196 | needs_review | ready | 56,663 |
| TR12J_OCC.stl | 26,966 | needs_review | ready | 220,721 |

To reproduce, point `folder` at the local Open CASCADE data directory. Run with each installed version. For a separate recovery test we wrote each intact mesh as binary STL, then removed the first triangle in a second export. All four copies matched the complete oriented reference after [explicit restoration](auto.md#restore-known-missing-faces) and readback. The missing faces were injected faults.

```python
from pathlib import Path
from mesh_repair_advanced.cad import mesh_check
from mesh_repair_advanced.io import load_mesh

folder = Path("/usr/share/opencascade/data/stl")
for name in ("shape", "sh1", "sh2", "TR12J_OCC"):
    path = folder / (name + ".stl")
    limit = 10 * len(load_mesh(path).faces)
    result = mesh_check(path, acceptance={"max_broadphase_tests": limit})
    print(name, result["status"], result["intersections"]["broadphase_pairs_examined"])
```

## Reproduce the whole-file study

From the repository root, install the versions in the [workflow](../.github/workflows/whole-glb.yml). The following command downloads one hash-checked GLB from the [generated sample](../benchmarks/generated/README.md), evaluates its original indices and removes temporary geometry afterward. Use a fresh output directory.

```sh
python benchmarks/generated/whole.py intersections --id 4 --out elephant-run
```

The `INTERSECTION_ROW` JSON records each independent worker. `baseline` uses the retained scalar search and `optimized` uses the new search with the same default limits. `extended` also raises the comparison limits to the supported maxima and receives a longer deadline. Compare default profiles for algorithm changes. The extended profile measures the effect of additional resources. All three evaluate only the self-intersection kernel, without running repair, rendering or full asset acceptance.

`kernel_s` covers the search call. `wall_s` also includes process startup and input loading. `rss_mib` is the worker's peak resident memory where available. Timeout and error rows remain in the denominator. They omit unavailable measurements. Report search completion and conclusive verdicts separately. Never treat a timeout as a clean mesh.

## Results on the 100 pinned inputs

[Review the rows](../benchmarks/generated/study.json) · [GitHub Actions measurement](https://github.com/alphadl/mesh-repair-mcp/actions/runs/51814355204)

| Search | Deadline | Search complete | Pass | Fail | Unknown | Timeout |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Scalar baseline | 20 s | 0 | 0 | 59 | 25 | 16 |
| Indexed, default budgets | 20 s | 34 | 0 | 44 | 33 | 23 |
| Indexed, higher budgets | 50 s | 77 | 6 | 47 | 24 | 23 |

Search completion overlaps with the four outcome columns. The indexed search finished more files at equal limits, but also timed out more often and returned fewer early failures. An incomplete search can find a violation. A different order can reach a different set of contacts before stopping. Twenty-four completed extended searches remained inconclusive. The six passes apply only to this floating-point check on indexed geometry. These measurements do not establish a universal speedup or a repair rate.

## Strict replay on identical GLB copies in 0.10

The [41-file MCP run](../benchmarks/agent_delivery/review-0.10.0.json) compared the outputs to the original target definitions. The [0.10 strict ledger](../benchmarks/agent_delivery/strict-0.10.0.json) uses the same 33 candidate hashes as the [0.9 strict baseline](../benchmarks/agent_delivery/strict-0.9.0.json). Every source stayed intact. Independent checks covered 264 deleted triangles, including two full CSV reports. The 8 controls required no cleanup.

| Strict geometry check | Ready | Needs review | Failed |
| --- | ---: | ---: | ---: |
| 0.9.0 | 0 | 22 | 11 |
| 0.10.0 | 6 | 16 | 11 |

Eight copies reached the self-intersection stage. All eight previously hit the comparison cap. Six now pass with complete floating-point coverage. Two remain unresolved at the chosen tolerance because of very thin triangles. The other 25 stopped at earlier checks. Their null intersection results mean the test did not run. This replay changes both the algorithm and the broad-phase budget. It measures strict geometry verification on the specified copies. It cannot measure general repair success, appearance or agent performance.

Run from the repository root with the 0.10.0 wheel installed. The first command recounts evidence offline. The next two require the original, hash-matched GLBs named by three-digit ID in the supplied directory. The output filenames must be new.

```sh
python -m benchmarks.agent_delivery.strict_trial --check benchmarks/agent_delivery/strict-0.10.0.json
python -m benchmarks.agent_delivery.review_trial --originals originals --out review-replay.json
python -m benchmarks.agent_delivery.strict_trial --originals originals --output strict-replay.json
```
