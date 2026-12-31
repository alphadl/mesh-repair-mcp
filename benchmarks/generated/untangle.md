# Local self-intersection repair on textured GLBs

[Measurements](untangle.json) · [0.13 baseline](geometry-0.13.0.json) · [GLB workflow](../../docs/glb.md)

**36 of 37** models in the original seam reconstruction cohort produced ready pairs with local repair enabled. The 25 pairs that already passed in 0.13 retained identical SHA-256 hashes for both files. The other 12 had 143 intersecting triangle pairs. All 12 cleared the intersection checks, 11 passed the local shape limits, and one was saved for review.

The 37 cases came from the [100-file audit](README.md#seam-reconstruction-in-013). Exact position grouping closed their indexed boundaries and passed the initial topology screen. All 12 repair cases came from Hunyuan3D-2.1 and informed development of the solver. This replay tests that same cohort. It cannot estimate success on unseen inputs or on the other 63 models.

[0.14.1 Auto MCP replay](auto-glb.md) · [Fixed-connectivity limit on 096](096.md)

## Results for the 12 repairs

The repaired copies retained all 480,000 original triangles in order. Local adjustments moved 218 distinct positions across the files, affecting 884 triangles. All 24 embedded images kept both their encoded bytes and decoded pixels. Render indices, UVs and materials were preserved. Each of the 12 input files had a JPEG marked as PNG. The replay corrected those declarations without re-encoding the images.

| ID | Intersections | Moved positions | Max shift | Max rotation | Principal stretches | Pixels with RGB change > 8 | Result |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 000 | 3 → 0 | 5 | 0.070801% | 21.24° | 0.85386–1.17116 | 15 | verified |
| 009 | 11 → 0 | 14 | 0.072962% | 21.89° | 0.84988–1.17682 | 0 | verified |
| 015 | 23 → 0 | 34 | 0.052846% | 20.27° | 0.86007–1.16273 | 29 | verified |
| 018 | 3 → 0 | 6 | 0.001413% | 0.42° | 0.99705–1.00322 | 1 | verified |
| 036 | 3 → 0 | 5 | 0.022305% | 6.69° | 0.95145–1.05100 | 0 | verified |
| 054 | 3 → 0 | 6 | 0.000867% | 0.26° | 0.99839–1.00194 | 0 | verified |
| 057 | 5 → 0 | 8 | 0.065531% | 19.66° | 0.86396–1.15746 | 27 | verified |
| 063 | 6 → 0 | 12 | 0.028142% | 8.44° | 0.94667–1.06481 | 0 | verified |
| 084 | 6 → 0 | 11 | 0.001792% | 0.54° | 0.99601–1.00401 | 4 | verified |
| 087 | 3 → 0 | 6 | 0.024058% | 7.22° | 0.94773–1.05515 | 6 | verified |
| 096 | 74 → 0 | 105 | 0.099901% | 43.13° | 0.80018–1.24971 | 47 | review |
| 099 | 3 → 0 | 6 | 0.007888% | 2.37° | 0.98255–1.01776 | 0 | verified |

The limits apply to every affected triangle. A position may move up to 0.1% of the original bounding box diagonal. A face normal may rotate by up to 30°. Both principal stretches must stay within [0.80, 1.25]. A stretch of 1 preserves length in that direction.

**File 096** cleared all 74 crossings. Face 38936 (zero-based) rotated 43.13°, exceeding the limit. The run saved the pair as `review-render.glb` and `review-geometry.glb` for this case. The image comparison includes this pair. The ready total excludes it.

## Independent checks

- A raw GLB reader reopened both copies, matched every oriented triangle corner, reconstructed the sparse `EXT_mesh_manifold` mapping and verified the seam groups. The closed copy had paired directed edges and passed libigl edge and vertex manifold checks.
- The package ran its full native intersection check on reopened geometry. The benchmark repeated CGAL detection through libigl on the reloaded surface. It computed face rotations from cross and dot products and principal stretches from QR factorizations of the two edge frames.
- Blender 4.3.2 rendered each original and candidate at six matched 512 × 512 poses using Cycles CPU, four samples and a fixed seed. All 72 repeated original views matched their controls exactly. The initial 192 × 192 camera used to set up each scene is excluded.
- Across the 72 image pairs, 36 matched byte for byte after decoding. Of 3,782,634 foreground pixels, 781 changed in RGBA and 129 (0.00341%) differed by more than 8 levels in at least one 8-bit RGB channel. Foreground includes pixels with nonzero alpha in either image. Fully transparent pixels use zero RGB. With alpha ≥ 128 as the silhouette cutoff, 4 pixels switched between foreground and background.

Six views cannot establish hidden-surface fidelity, design intent or printability. An unchanged texture image does not guarantee an identical rendering when the mapped surface moves.

## Reproduce

To validate the checked-in inventory, limits and totals with the Python standard library, run the following command from the repository root.

```sh
python benchmarks/generated/untangle_recount.py
```

For a fresh replay, use Python 3.12 and Blender 4.3.2 on PATH. Get the [pinned 3D Arena outputs](https://huggingface.co/datasets/3d-arena/3d-arena/tree/7ccea51c54a516056d45e089d0436b39dd7d8dd0/outputs) for the 37 rows marked `screened` in the 0.13 baseline. Each input path in the dataset is `outputs/<model>/<prompt>.glb` using the `native` rows of [results.json](results.json). Save the files locally under their three-digit IDs, such as `000.glb` and `003.glb`. The runner verifies every source hash before processing.

```sh
python -m pip install 'mesh-repair-mcp[untangle]==0.14.0' numpy==2.6.0 scipy==1.18.1 Pillow==13.0.0 libigl==2.6.3 threadpoolctl==3.8.0
python -I benchmarks/generated/untangle_trial.py --originals /path/to/originals --output replay.json
python benchmarks/generated/untangle_recount.py replay.json
```

Use `--work retained` with a new directory to keep the local outputs. The trial enables `geometry_copy`, `fix_image_types` and `untangle` on every case. It records withheld cases even when no candidate is available. Renderer and solver results may vary across environments. Compare source and output in the same run.
