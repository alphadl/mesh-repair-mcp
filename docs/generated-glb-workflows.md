# Two cats, one verified repair

Hunyuan3D-2.1 and TRELLIS.2-4B each made a cat from the prompt `a_cat`. Count edges by exact position and both cats have zero boundary edges. One still has three pairs of intersecting triangles. The other has an edge shared by more than two triangles. They need different treatment.

[Explore the two examples](https://liamding.cc/mesh-repair-mcp/generated-glb/) · [Four-file replay script](../examples/generated-glb/replay.py) · [All 100 results](../benchmarks/generated/auto-glb.md)

## Set up once

Start in the root of this repository. Use a fresh Python 3.12 environment. The commands below pin the packages used for the published replay on Linux. The optional `untangle` dependencies include native code. You need a platform with a compatible libigl wheel.

```sh
python -m pip install 'mesh-repair-mcp[untangle]==0.14.1' numpy==2.6.0 scipy==1.18.1 Pillow==13.0.0 libigl==2.6.3 threadpoolctl==3.8.0
```

Open `examples/generated-glb/index.html` in a browser to explore the measurements offline. For the hands-on examples, each command below downloads two existing GLBs from a [fixed 3D Arena snapshot](https://huggingface.co/datasets/3d-arena/3d-arena/tree/7ccea51c54a516056d45e089d0436b39dd7d8dd0/outputs). You can skip the download by replacing `--download` with `--originals /path/to/numbered-files`. The program expects names like `000.glb`. It runs locally on CPU, without either model or a GPU.

Use a **new folder name** on each run. The script verifies input sizes and hashes, runs Auto, then compares the decisions, blockers and GLB hashes against the [published MCP ledger](../benchmarks/generated/auto-glb-0.14.1.json). If a hash differs, keep the report and investigate before using the copy.

## Hunyuan3D-2.1 · Keep the textures while moving five points

```sh
python -I examples/generated-glb/replay.py hunyuan run-hy --download
```

1. Open `run-hy/000/report.html`. The cat has 15,762 boundary edges by vertex ID. Matching exact XYZ positions closes the seams, but three triangle pairs still intersect.
2. Compare `run-hy/000.glb` with `run-hy/000/render.glb` in a viewer. Auto moved five distinct positions, affecting 22 of 40,000 triangles. It kept both embedded images byte for byte and corrected one JPEG that the file labeled as PNG. A small change in shape can still change the rendered pixels.
3. In `run-hy/000/report.json`, check `geometry_copy.untangle`. The count goes from three pairs to zero and the largest face normal rotation is 21.24°. The top-level verdict is `ready`. Use `geometry.glb` for the closed surface and `render.glb` for the textured view.
4. Open `run-hy/096/report.html`. All 74 intersections cleared. Face 38936 rotated 43.13°, beyond the 30° limit. Keep both `review-*.glb` files out of downstream jobs. [Why the same triangles cannot meet these limits](../benchmarks/generated/096.md)

## TRELLIS.2-4B · Check what a seam would connect

```sh
python -I examples/generated-glb/replay.py trellis run-tr --download
```

1. Open `run-tr/001/report.json`. Compare `indexed.boundary` (63,292) and `positions.boundary` (0). These are two counts on the same source. No repair has happened yet.
2. Check `positions.nonmanifold` (1) and `introduced_nonmanifold_vertices` (2). Both new vertex defects lie on the edge shared by more than two faces. Three degenerate triangles also remain. Auto stops before crossing repair and returns `needs_review` with no output paths. Inspect the source around the reported regions before deciding which parts belong together.
3. Now open `run-tr/043/report.html`. This T-shirt passes after seam reconstruction alone. In the JSON, `geometry_copy.untangle.status` reads `not_needed`. The original 285,516 triangles keep their coordinates. Look at the side view before printing. The shortest side of its [bounding box](../benchmarks/generated/solids-0.13.0.json) is only 0.198% of the longest.

## Try a local export

Keep the original GLB. Start with a single opaque, indexed triangle mesh in a static scene. See the [scope and exclusions](glb.md#recover-a-closed-geometry-copy) for details. These examples use specific exports, so check your own exporter settings, extensions and materials.

```sh
mesh-repair auto my-model.glb --untangle --fix-image-types --out-dir my-check
```

The CLI exits with 0 for ready, 3 for review, 1 for failure and 2 for input errors. The replay script above treats the two expected review decisions as successful reproductions. For [MCP Auto](auto.md#static-glb-files), pass `untangle=true` and `fix_image_types=true` to `mesh_auto_repair` with the same optional dependencies installed.

Only use a pair when `status` is `ready`, `export_verified` is true and both `output_path` and `render_path` are present. Check appearance, scale and wall thickness for your intended use. The 12 Hunyuan3D crossing cases informed solver development. These four examples illustrate specific decisions and do not estimate success on unseen models.
