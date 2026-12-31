# Auto MCP replay on 100 static GLBs

[Per-file hashes and blockers](auto-glb-0.14.1.json) · [Original inventory](results.json) · [Interactive results](https://liamding.cc/mesh-repair-mcp/untangle/) · [Run the example](../../docs/auto.md#static-glb-files)

Mesh Repair MCP 0.14.1 returned **56 verified pairs and 44 review decisions**. Each request ran through a fresh installed Auto server over stdio with `untangle=true` and `fix_image_types=true`. The original 100 inputs were never overwritten. These outcomes describe this corpus. The 12 crossing cases were used during solver development.

| What the model needed | Files | Ready pairs | Review |
| --- | ---: | ---: | ---: |
| Already closed with no geometric edits needed | 20 | 20 | 0 |
| Exact seam reconstruction only | 25 | 25 | 0 |
| Exact seams plus local crossing repair | 12 | 11 | 1 |
| Numerical resolution limited the verification | 1 | 0 | 1 |
| Other topology blockers | 42 | 0 | 42 |
| Total | 100 | 56 | 44 |

The 20 already-closed inputs were untextured TripoSG models. Their positions and indices stayed unchanged. They contribute no evidence for texture repair. The 25 seam-only pairs match 0.13 byte for byte. The 12 remaining pairs in the [original seam cohort](untangle.md) cleared 143 crossing pairs. All 74 GLB files from that 37-model cohort, including the two review files, match the 0.14.0 hashes. The [six-view Blender comparisons](untangle.md#independent-checks) therefore cover these identical files. They are not a new set of camera angles.

## What stayed in review

- **096** cleared 74 crossings but face 38936 rotated 43.13°. The limit is 30°. A [checkable obstruction on 11 positions](096.md) rules out an embedded solution with the same triangle connectivity, synchronized seam positions and the current displacement and normal bounds. A topology-changing repair would need separate criteria for mapping surface detail.
- **038** had 1,127,852 triangles. The floating-point search found no crossing but reported limited numerical resolution. Auto kept the result unknown.
- **090** had nonmanifold and degenerate geometry. A verified image declaration correction produced only a render copy. The Auto response did not expose a deliverable path.
- The other 41 outputs contained reports only. Blocker labels overlap. A review decision can reflect incomplete evidence as well as a known defect.

## Independent checks

The 56 ready pairs contain 26,373,540 triangles. We matched oriented corners, render indices, materials, UVs and all 72 embedded images on these pairs. Both the original image bytes and decoded pixels matched. The 57 saved geometry files, including the review copy, had positive triangle areas, manifold edges and vertex links, and zero intersections in an independent libigl/CGAL readback.

The Khronos glTF Validator (2.0.0-dev.3.10) reported zero errors across the 115 emitted GLBs. Those files comprise 112 ready outputs, two review files and the render-only correction. There were 102 inherited warnings on 34 render files, including embedded data URIs and alpha cutoff settings. A clean geometry check does not establish printability or visual identity from every direction.

## Reproduce the MCP replay

Use the same [pinned source revision](README.md) with files named `000.glb` through `099.glb`. Use a new output directory. The replay verifies input hashes before and after each call, checks the tool schema and saved report, rejects unintended handoffs and compares the 37 original pairs with the existing measurements. For a repeat on a different platform, investigate any changed hash before drawing conclusions.

```sh
python -m pip install 'mesh-repair-mcp[untangle]==0.14.1' numpy==2.6.0 scipy==1.18.1 Pillow==13.0.0 libigl==2.6.3 threadpoolctl==3.8.0
python -I benchmarks/generated/auto_glb_trial.py /path/to/originals replay
python -I benchmarks/generated/check_096.py /path/to/originals/096.glb
```

Compare `replay/ledger.json` with the [published ledger](auto-glb-0.14.1.json) as JSON. The replay does not run Blender or the external validator. The [separate geometry and appearance trial](untangle.md#reproduce) covers the original 37 cases.
