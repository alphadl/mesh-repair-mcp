# What survives export? 1,000 generated GLBs across 20 generators

[Explore every file](https://liamding.cc/mesh-repair-mcp/glb-1000/) · [Inputs and hashes](inputs.json) · [Full report](report.json) · [Original 100-file study](../generated/auto-glb.md)

**377 of 1,000 files produced a verified geometry and render pair.** Of those, 96 already had closed indexed geometry, 244 needed exact seam reconstruction without moving positions, and 37 passed after local changes to vertex positions. The last group cleared 190 intersecting triangle pairs. Some files also needed image type corrections.

We ran the installed [Mesh Repair MCP 0.14.1](https://pypi.org/project/mesh-repair-mcp/0.14.1/) on 288,379,184 input triangles. The server returned 379 ready decisions, 510 requiring review and 111 failed checks. An additional format check held back 2 of the 379 ready decisions. All 1,000 files count in the denominator. **The ready fraction measures coverage of this workflow.** It includes inputs that needed no geometry repair.

## What changed the decision?

- [TRELLIS, file 044](https://liamding.cc/mesh-repair-mcp/glb-1000/#file-044) cleared six intersecting pairs on a barred owl. Fourteen triangles exceeded at least one shape limit. The face normal at index 152 turned 52.87° against a limit of 30°. The pair stayed in review.
- [3DTopia-XL, file 049](https://liamding.cc/mesh-repair-mcp/glb-1000/#file-049) used the same prompt. Its six pairs cleared with a maximum normal change of 7.10° and both saved files passed.
- [SPAR3D, file 087](https://liamding.cc/mesh-repair-mcp/glb-1000/#file-087) passed the MCP geometry checks. Khronos reported two errors on the render copy. The input had the same counts and diagnostic codes, including `ACCESSOR_VECTOR3_NON_UNIT`. This is why the benchmark reports MCP and final outcomes separately.

## Per-generator counts

Each row contains 50 GLBs, one for each of the same 50 prompt IDs. Closed, Seam and Local partition Ready. Review includes the Format subset. Ready + Review + Failed = 50. The last column records actual engine failure decisions, including cases outside the solver's supported scope.

| Generator | Ready | Closed | Seam | Local | Review | Of which format | Failed |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 3DTopia-XL | 14 | 0 | 6 | 8 | 26 | 0 | 10 |
| BLIP-3D | 2 | 0 | 2 | 0 | 48 | 0 | 0 |
| Hi3D-1.0 | 0 | 0 | 0 | 0 | 50 | 0 | 0 |
| Hi3DGen | 23 | 23 | 0 | 0 | 19 | 0 | 8 |
| Hunyuan3D-2 | 29 | 0 | 29 | 0 | 1 | 0 | 20 |
| Hunyuan3D-2.1 | 48 | 0 | 30 | 18 | 2 | 0 | 0 |
| InstantMesh | 40 | 40 | 0 | 0 | 10 | 0 | 0 |
| MeshFormer | 0 | 0 | 0 | 0 | 16 | 0 | 34 |
| Meshy-6 | 1 | 0 | 1 | 0 | 49 | 0 | 0 |
| Real3D | 0 | 0 | 0 | 0 | 50 | 0 | 0 |
| SF3D | 40 | 0 | 40 | 0 | 2 | 0 | 8 |
| SPAR3D | 42 | 0 | 42 | 0 | 3 | 2 | 5 |
| Strawb3rry | 41 | 0 | 41 | 0 | 9 | 0 | 0 |
| TRELLIS | 16 | 0 | 10 | 6 | 33 | 0 | 1 |
| TRELLIS.2-4B | 3 | 0 | 3 | 0 | 47 | 0 | 0 |
| TripoSG | 31 | 31 | 0 | 0 | 19 | 0 | 0 |
| TripoSR | 0 | 0 | 0 | 0 | 50 | 0 | 0 |
| UniLat3D-Mesh | 10 | 0 | 5 | 5 | 39 | 0 | 1 |
| Unique3D | 2 | 2 | 0 | 0 | 25 | 0 | 23 |
| Zaohaowu3D | 35 | 0 | 35 | 0 | 14 | 0 | 1 |
| **Total** | 377 | 96 | 244 | 37 | 512 | 2 | 111 |

The comparison describes the stored exports and this specific checker. The generator labels come from 3D Arena. Differences in resolution, intended topology, normals and materials affect eligibility. For example, the local solver accepts at most 100,000 faces and 128 completely enumerated crossings, requires an identity transform and declines authored normals or tangents. A deliberate opening can be correct for an asset. A failed check cannot establish that a different representation or repair would fail.

The most frequent blockers were `unpaired_boundary` (363), `grouped_vertex_defect` (315), `positions_nonmanifold` (230), `indexed_degenerate` (164). One file can have several. Missing pair counts indicate that no count was reported. Counts on failed or incomplete searches can be partial.

### Why the generator mix matters

The original three export sources (Hunyuan3D-2.1, TRELLIS.2-4B and TripoSG) contributed 82 ready pairs across 150 new files. They account for only 15% of this study. Comparing the headline percentage directly with 56/100 from the earlier replay would mix changes in the sample and the acceptance criteria.

- **Hunyuan3D-2.1** had 30 seam-only passes and 18 local repair passes. Of the other two, one exceeded a shape limit and one had degenerate triangles.
- **TRELLIS.2-4B** had 46 files with duplicate triangles and non-manifold edges after grouping coincident positions. Blindly welding matching positions would mask why these files need review.
- **TripoSG** had 31 ready files, all closed by index on input. **TripoSR** had unpaired boundary edges in all 50. The two labels describe different output sources and have very different repair needs.

## Sampling and scope

- The source is [3D Arena](https://huggingface.co/datasets/3d-arena/3d-arena) at [7ccea51](https://huggingface.co/datasets/3d-arena/3d-arena/tree/7ccea51c54a516056d45e089d0436b39dd7d8dd0/outputs). We measured existing public generator outputs. We did not run inference or redistribute the assets.
- [Selection code](select_inputs.py) fixes 20 generator labels with public GLBs and a shared input pool, including both Hunyuan3D versions, TRELLIS and TRELLIS.2, TripoSG and TripoSR. These are 20 export sources, some from the same model family. The study does not cover every available generator.
- We removed the 34 prompt IDs used by the earlier 100 files. Of the 64 remaining prompt IDs common to all 20, we took the first 50 by ascending SHA-256 of UTF-8 `glb1000-v1/<prompt>`. The 1,000 different SHA-256 digests are disjoint from the original 100. We matched model, input and filename to dataset metadata, then checked size and hash against the pinned inventory. There were no substitutions.
- These are 50 matched prompts, with correlated outputs for each prompt. The design supports comparisons within this set. It cannot measure population-wide success, visual quality, physical strength or printability. The original 100 remain a separate development set with a different generator mix. This study extends the Auto MCP replay. The patch-tool comparison and Blender renders remain specific to the original cohort.

## Checks on the saved files

Each file gets a fresh stdio Auto server. [The runner](run.py) checks the version, catalog and request, then calls `mesh_auto_repair` with `untangle=true` and `fix_image_types=true`. It verifies the original SHA-256 again after the call and compares the MCP response to the saved JSON report. An incomplete call, missing measurement or inconsistent handoff stops report assembly.

1. A ready decision requires hashes for both saved files, a verified geometry readback with matching oriented corners, passing vertex links, and a complete floating-point intersection check with no violating or uncertain pairs. The render check covers texture bytes, materials, indices and attributes apart from approved position changes.
2. [Khronos glTF Validator](check_assets.cjs) 2.0.0-dev.3.10 ran on 763 emitted files, including review copies. Both members of every accepted pair must have zero errors and an untruncated report. Warnings are allowed. Across the 754 accepted files there were 270 warnings. For each format hold we also checked the original file. The source and render summaries agreed on error and warning counts and the combined set of diagnostic codes.
3. [A separate replay](crosscheck.py) reproduced output hashes for all 41 unique inputs with saved position changes or a format hold. For the 39 with changed positions we reopened the saved GLBs with a separate reader, rechecked triangle order, vertex links, edge pairing, nondegenerate areas and image contents, and recounted crossings with libigl/CGAL. Every one had zero remaining crossings. The local fidelity check limits displacement to 0.1% of the source bounding-box diagonal, face normal change to 30° and per-face stretch to [0.80, 1.25]. Of these, 2 stayed in review for exceeding a shape limit.
4. The ledger preserves source and output hashes, raw MCP outcome, final outcome, blockers, validation summaries and replay evidence. Geometry readback and format checks cannot establish how a renderer will display the model in every view.

## Reproduce

From the repository root, check the published totals offline with Python 3.12.

```sh
python -I benchmarks/glb1000/recount.py
```

For a full run use a new environment and new output directories. The run used Linux x86-64, Python 3.12.16, Node 24.24.0 and curl. The public model downloads total 8.46 GB before replay downloads. Files are processed in temporary directories. Reduce the job count if memory is limited.

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install 'mesh-repair-mcp[untangle]==0.14.1' numpy==2.6.0 scipy==1.18.1 Pillow==13.0.0 libigl==2.6.3 threadpoolctl==3.8.0
b=benchmarks/glb1000
npm install --prefix "$b" --ignore-scripts --no-save --package-lock=false gltf-validator@2.0.0-dev.3.10
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
python -I "$b/select_inputs.py" > inventory.json
cmp inventory.json "$b/inputs.json"
python -I "$b/run.py" rows --jobs 2
python -I "$b/crosscheck.py" rows checks --jobs 2
python -I "$b/recount.py" --assemble rows checks --report local.json
python -c 'import json,sys; sys.exit(json.load(open("local.json")) != json.load(open("benchmarks/glb1000/report.json")))'
python -I "$b/build_page.py" local.json preview/index.html
cp local.json preview/report.json
```

For a quick check use `python -I benchmarks/glb1000/run.py sample --ids 0 44 87`. Individual IDs are zero-based within this study. Only the full matrix can be assembled into a final report. Investigate any change in hashes or floating-point metrics before comparing runs across platforms.
