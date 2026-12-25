# Auditing 100 generated GLBs

[Explore the results](https://liamding.cc/mesh-repair-mcp/generated/) · [中文报告](https://liamding.cc/mesh-repair-mcp/generated/?lang=zh) · [Measurements](results.json) · [Five-shard run](https://github.com/alphadl/mesh-repair-mcp/actions/runs/51802791859)

**Should an agent fill every open edge it sees?** In 52 of these files, boundary edges disappear when vertices at exactly the same position share an index. All 52 declare UV coordinates. Ten of the 52 also acquire edges with more than two incident faces in that view. Preserve the original indexing and check how an asset uses seams and coincident surfaces before changing it.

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

The recipes exercise kernels directly, including the NumPy backend and Blender's BMesh operations. They bypass agent routing, the new Blender extension, export checks and review policies. Timings include conversion and any first-call imports. The samples are small and the hosts are shared. This experiment measures local preservation and recovery only. Whole-asset repair rates, texture retention and relative application speed remain unmeasured.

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
