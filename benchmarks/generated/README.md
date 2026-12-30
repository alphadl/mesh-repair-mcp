# Auditing 100 generated GLBs

[Explore the results](https://liamding.cc/mesh-repair-mcp/generated/) · [中文报告](https://liamding.cc/mesh-repair-mcp/generated/?lang=zh) · [Measurements](results.json) · [Five-shard run](https://github.com/alphadl/mesh-repair-mcp/actions/runs/51802791859)

**Should an agent fill every open edge it sees?** In 52 of these files, boundary edges disappear when vertices at exactly the same position share an index. All 52 declare UV coordinates. Ten of the 52 also acquire edges with more than two incident faces in that view. Preserve the original indexing and check how an asset uses seams and coincident surfaces before changing it.

## Version 0.8 whole-file verification

[Inspect individual files](https://liamding.cc/mesh-repair-mcp/verification/) · [中文结果](https://liamding.cc/mesh-repair-mcp/verification/?lang=zh) · [Measurements](study.json) · [GLB run](https://github.com/alphadl/mesh-repair-mcp/actions/runs/51814423226) · [Search run](https://github.com/alphadl/mesh-repair-mcp/actions/runs/51814355204)

The [static GLB reader](../../docs/glb.md) reproduced both sets of counts below on all 100 files. In each of the 52 cases with disappearing boundaries, at least one sampled boundary pair differed in UV coordinates. Sampling cannot identify the reason for every boundary. Of the 100 inputs, 21 passed these edge checks, 44 needed review, 27 retained defects and 8 produced index-only copies. All eight are TripoSG files. The independent reader checked the remaining indexed surface and attribute payloads. All original hashes remained unchanged. See the [delivery protocol](../../docs/agent-evaluation.md) for the separate synthetic tasks.

The [self-intersection study](../../docs/intersections.md) uses the original indexed triangles in fresh processes. Contacts between unwelded vertices can count as violations. Completion, conclusive verdicts and timeouts are separate measures. Timings describe these shared runners.

Run `python benchmarks/generated/study.py --out verification-site` to validate the pinned records and rebuild the bilingual page. To recompute the measurements, use both choices in the [workflow](../../.github/workflows/whole-glb.yml) or run `whole.py delivery --out audit` and `whole.py intersections --out search` from this folder. Each output directory must be new. Retain all 100 `DELIVERY_ROW` and `INTERSECTION_ROW` records by ID, including timeouts. The JSON joins each delivery row to its pinned prompt, stores the separate `CONTROL_ROW` scores by policy and lists the two operator-reported trials separately.

## Whole-file measurements

[3D Arena](https://huggingface.co/datasets/3d-arena/3d-arena/tree/7ccea51c54a516056d45e089d0436b39dd7d8dd0/outputs) provides the public source files. The sample contains 58,627,353 triangles. Each cell below counts **files** with at least one occurrence. The two numbers use the loaded indices and then exact position groups. Both describe the same input file.

| Generator | Files | Boundary | Edge with >2 faces | Duplicate triangle | Zero area | Winding conflict |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Hunyuan3D-2.1 | 34 | 34 → 0 | 1 → 1 | 0 → 0 | 1 → 1 | 0 → 0 |
| TRELLIS.2-4B | 33 | 33 → 15 | 4 → 27 | 9 → 25 | 23 → 23 | 3 → 0 |
| TripoSG | 33 | 4 → 4 | 0 → 0 | 3 → 3 | 9 → 9 | 0 → 0 |
| Total | 100 | 71 → 19 | 5 → 28 | 12 → 28 | 33 → 33 | 3 → 0 |

- [Sampling and measurement code](collect.py) orders shared prompt stems by the SHA-256 of `mesh-repair-v1/` plus the stem, selects the first 33 for all three generators, then adds the first remaining Hunyuan3D-2.1 file by the same rule. Use the 33 matched triples for paired comparisons. This fixed selection does not estimate prevalence in all generated models.
- Every file is checked against its recorded source length and LFS SHA-256. The JSON contains identifiers and derived measurements. Original assets stay with the source dataset. Review its license and model terms before reuse.
- We ignore appearance references in memory and load the scene with Trimesh processing off. UV presence means at least one primitive declares `TEXCOORD_0`. It says nothing about UV quality. Position grouping uses exact equality after loading, with no distance threshold. It can merge separate parts or intentional seams.
- Duplicate tests ignore winding. Edge incidence excludes zero-area triangles and includes duplicate faces. Winding conflicts require two incident faces traversing the edge in the same direction. Neither view establishes design intent, self-intersection freedom or printability.

## Vertex links

[Issue #20](https://github.com/alphadl/mesh-repair-mcp/issues/20) asks what
edge counts miss. Two closed cubes with separate IDs at one coincident corner
have zero boundaries and zero edges with more than two faces under both rules.
Exact XYZ grouping turns two independent rings into one vertex with two fans.

We reloaded all 100 pinned GLBs. Lengths, SHA-256 digests before and after
inspection, and all seven historical metrics in both views matched. All 200
vertex checks completed. [Derived counts](vertex-links.json) contain no meshes.

| Files | N | Indexed affected | Grouped affected | First affected | Count rose | New locations | New disconnected fans without an incident >2 edge |
|---|---:|---:|---:|---:|---:|---:|---:|
| All | 100 | 65 | 29 | 0 | 19 | 28 | 24 |
| All boundaries disappeared | 52 | 50 | 14 | 0 | 6 | 13 | 9 |
| Of those, no grouped edge with >2 faces | 38 | 36 | 0 | 0 | 0 | 0 | 0 |

Every cell counts files. In the JSON, `indexed` and `positions` count
affected vertices per view. `resolved`, `persistent` and `introduced` count
distinct XYZ locations affected before only, in both views and after only.
Several indexed defects can share a location. `new_disconnected` is the last
column's per-file vertex count.

The offline recount also reports `fewer_with_new`. Files 001, 004, 022, 031,
061, 064, 067, 079 and 088 had lower counts but newly affected locations.
Seven of these nine were in the subset of 52.

A file is first affected if the indexed count was zero and the grouped count
is positive. A new location is a bad position
group whose original IDs all had regular links. This can happen even when the
overall count drops. The last column excludes vertices touching an edge with
more than two faces. Other edges elsewhere in the file may still be flagged.

File 061 went from 126 affected vertices to one. That one is new. Source
IDs 71407, 88137 and 150166 map to grouped ID 109728. Its ten triangles
form separate six- and four-triangle rings. No grouped edge has more than
two faces, but 138 boundaries remain elsewhere. In contrast, none of the 38
files in the last row exhibited the closed-cube pattern. These counts do not
establish watertightness, design intent or safe welding.

Run `python benchmarks/generated/recount.py` for the offline comparison.
With the updated package installed, add `--inputs originals --out fresh.json`
to recompute from the exact files named `000.glb` through `099.glb`. The
script rejects incomplete coverage, changed inputs and historical mismatches.
The new JSON must match `vertex-links.json`. The original edge measurements
and historical delivery verdicts remain unchanged.

## Local recovery with known answers

[Patch selection and scoring](compare.py) take one connected 256-triangle open surface from each position view. Growth starts near a large triangle and can try alternative seeds. Accepted patches have a boundary and no detected duplicates, zero-area triangles, winding conflicts or edges with more than two incident faces. This deliberately selects simple local surfaces. We run each [recipe](adapters.py) twice per patch, once untouched and once with one reversed face, one duplicate, one degenerate triangle and an unused vertex together.

| Recipe | Untouched geometry | Untouched + winding | Damaged geometry recovered | Recovered + winding |
| --- | ---: | ---: | ---: | ---: |
| Mesh Repair MCP 0.7.1 NumPy clean + orient | 100 | 100 | 100 | 100 |
| Trimesh | 100 | 100 | 100 | 100 |
| PyMeshLab | 100 | 100 | 100 | 100 |
| Blender 4.3 BMesh | 100 | 69 | 100 | 69 |
| MeshLib | 98 | 2 | 0 | 0 |
| PyMeshFix | 95 | 95 | 0 | 0 |

Each column is out of 100. All 1,200 calls returned geometry. Zero matches means the output differed from the reference under that test. Strict geometry matching requires one-to-one nearest vertices within 0.000001 times the patch bounding-box diagonal and an identical triangle multiset after reindexing. Winding also requires the original direction up to cyclic rotation. A global reversal of an open patch fails that last check even when internally consistent. A method that closes a boundary or alters connectivity can fail by design.

The recipes exercise kernels directly, including the NumPy backend and Blender's BMesh operations. They bypass agent routing, the new Blender extension, export checks and review policies. Timings include conversion and any first-call imports. The samples are small and the hosts are shared. This experiment measures local preservation and recovery only. The separate whole-file checks above cover index cleanup. General repair success, visual fidelity and relative application speed remain open questions.

## Reproduce

Python 3.11 with the standard library is sufficient to validate the checked-in data from the project root.

```sh
python benchmarks/generated/summarize.py --check benchmarks/generated/results.json
```

For a fresh run, start the [Generated mesh audit](../../.github/workflows/generated.yml) workflow manually. It downloads about 1.43 GB of source data across five Linux workers, installs the [pinned kernels](requirements.txt), and runs each adapter in a separate process. See the [measured revision](https://github.com/alphadl/mesh-repair-mcp/tree/eac58927fbd1eeff6d5ae1779c46e9854fe3f90f/benchmarks/generated) for the exact implementation. Keep the run ID paired with its own logs. While the original logs remain available, they can be reconstructed with GitHub CLI.

```sh
gh run view 51802791859 --repo alphadl/mesh-repair-mcp --log | python benchmarks/generated/summarize.py --run 51802791859 > /tmp/arena-results.json
python benchmarks/generated/summarize.py --check /tmp/arena-results.json
```

The report reads a sibling `results.json` file. To view it locally, run `python -m http.server 8000 --bind 127.0.0.1 --directory benchmarks/generated` and open [report.html](http://127.0.0.1:8000/report.html).
