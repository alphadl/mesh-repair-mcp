# We made 366,469 boundary edges disappear without fixing a single triangle

*Liang Ding · Mesh Repair MCP · 27 December 2026*

The model was a black T-shirt with a peace sign. Its file contained 291,066 triangles. Our first check found **366,469 boundary edges**. A second check found **zero**.

We hadn't changed the file. We hadn't even moved a vertex.

One more number changed, too. The count of edges shared by more than two triangles went from **5 to 65,350**. If we'd rewarded an AI agent for driving the boundary count to zero, this would have looked like a spectacular success.

That T-shirt is file 076 in our audit of 100 AI-generated GLBs. Across **58,627,353 triangles**, we saw the same trap in different forms. A surprisingly consequential decision comes before you run a repair algorithm. What counts as the same vertex?

[Explore all 100 files](https://liamding.cc/mesh-repair-mcp/100-models/#explorer) · [Download the measurements](https://liamding.cc/mesh-repair-mcp/verification/study.json)

## Two triangles, six vertices, one seam

Imagine two triangles forming a square. If they share the same two vertex IDs along the diagonal, the diagonal has two incident faces. Only the four outer edges appear on the boundary.

Now cut the texture atlas along the diagonal. Each side can have a different coordinate in the texture image. An exporter can store two copies of each endpoint, at exactly the same XYZ position, with different UV coordinates. The square still looks continuous. Count edges by vertex ID and you now find **six** boundary edges, including both sides of the diagonal.

A boundary edge is an edge used by one triangle under a particular counting rule. A hole is a claim about the surface you intended to build. One hole can involve hundreds of edges. A UV seam can look like two open borders.

We measured every complete file twice, keeping the triangle list fixed.

1. **Indexed view.** Count connectivity using the vertex IDs supplied by the asset.
2. **Position view.** Temporarily assign one ID to vertices at exactly equal XYZ coordinates and recount. No tolerance, vertex motion or file write.

The second view lets us ask what a weld might connect. It can also connect unrelated parts that happen to touch. We never saved this diagnostic grouping as a repaired model.

## In 52 files, the entire boundary count went away

Of the 100 files, **71** had at least one indexed boundary edge. In **52** of those, the count fell to zero in the position view. All 52 declared UV coordinates. In every one, we sampled at least one pair of coincident boundary edges with different UVs. The sample shows evidence of seams without explaining every edge.

| Generator | Files | Files with boundary edges | Files with edges shared by 3+ faces |
|---|---:|---:|---:|
| Hunyuan3D-2.1 | 34 | 34 → 0 | 1 → 1 |
| TRELLIS.2-4B | 33 | 33 → 15 | 4 → 27 |
| TripoSG | 33 | 4 → 4 | 0 → 0 |
| **All** | **100** | **71 → 19** | **5 → 28** |

Each arrow compares the two views of the same files. The columns count files, so a single very dense object cannot dominate the totals.

Among the 52 files that lost every boundary, **10 acquired their first edge with more than two incident faces**. Four others already had such edges. The T-shirt belongs to that second group. We use it to show how large the disagreement can get, not how a typical file behaves.

## Three cats make the distinction concrete

The first three GLBs share the prompt `a_cat`. The Hunyuan3D file (000) had 15,762 indexed boundary edges. All disappeared with position grouping. All 1,024 sampled pairs differed in UVs. There were no edges with more than two faces in either view.

The TRELLIS file (001) went from 63,292 boundary edges to zero and acquired one edge with more than two faces. The TripoSG file (002) had zero of both in both views. A single “close every boundary” policy would have treated the first two cats alike and passed over the third. We still wouldn't know whether any of them could be printed.

For a counterexample, the fish in file 023 had 14 boundary edges under both rules. Exact coordinate grouping explains none of them. We would inspect those regions before deciding whether an opening belongs there.

## What should a repair agent do with that information?

Ask what the asset is for. A textured render, a collision mesh and a solid for printing have different requirements. For a render, preserve the texture seams. For a solid, inspect vertex connectivity and intersections, then check the exported file against the dimensions that matter. If the intended geometry is unknown, keep the original and report the uncertainty.

In a [separate cleanup replay](https://liamding.cc/mesh-repair-mcp/verification/#review) we selected 33 eligible files from this cohort and kept eight controls. The operation was narrow. Remove zero-area triangles and subsequent same-winding index duplicates while preserving the retained index order, attributes and embedded images. All 33 review copies passed that comparison. All eight controls stayed unchanged.

Then we [ran strict geometry checks](https://liamding.cc/mesh-repair-mcp/verification/strict-0.10.0.json) on the same 33 saved copies with version 0.10.0. **Six passed, 16 needed review and 11 failed.** A copy can preserve exactly what you asked it to preserve and still fail a different requirement. Even those six passes say nothing about rendered appearance or fit on a particular printer.

## Vertex links

**126 non-manifold vertices became one. The remaining one was new.**

We returned to the same 100 files to check a [corner-contact example suggested
by Séga Diarrah](https://github.com/alphadl/mesh-repair-mcp/issues/20).
Two closed cubes meet at a single corner. Give each cube its own ID there.
Every edge has two incident faces in both views. Group the corner by XYZ
and two disconnected rings now share one vertex.

We found a similar local pattern in file 061. Three source IDs (71407, 88137
and 150166) mapped to group 109728. Six triangles formed one ring and four
formed another. There were no edges with more than two incident faces in
either view. Unlike the cubes, this file still had 138 boundary edges elsewhere.

Across all 100 files, the number with a non-manifold vertex fell from 65 to 29.
In 28 files grouping introduced a defect at a location where every original
vertex had a regular link. **Nine of these 28 had a lower total count.**
Every one of the 28 already had a defect elsewhere before grouping.

Among the 52 files that lost every boundary, 13 had newly affected sites.
In nine of those files, at least one new site had no incident edge shared
by more than two faces. All 38 files with neither boundaries nor overfull
edges after losing their boundaries also had zero grouped vertex defects.
We saw no extra file-level rejection in that subset. The point of checking
locations is to see what changes even when the total goes down.

[Definitions and counts](../benchmarks/generated/README.md#vertex-links) ·
[Per-file measurements](../benchmarks/generated/vertex-links.json) ·
[Read a change report](glb.md#track-local-changes)

## Try it on your own GLB

With [uv](https://docs.astral.sh/uv/) installed, run this read-only inspection in a fresh output directory. The first invocation downloads the package. The model stays on your machine.

```sh
uvx --from mesh-repair-mcp==0.14.1 mesh-repair glb model.glb --out-dir audit
```

Open `audit/report.html`. In `audit/report.json`, compare `indexed.boundary` with `positions.boundary`. Then look at `positions.nonmanifold` and `seams.uv_split`. If one number falls and another rises, inspect the location before authorizing an edit. For a closed-solid requirement, run the command again with `--strict` and a new directory, and read `delivery_status`.

No GLB handy? [Inspect the textured sample](https://liamding.cc/mesh-repair-mcp/verification/sample-en.html) or [try a different repair with an approved reference](https://liamding.cc/mesh-repair-mcp/share/).

## How to reproduce the counts

We selected 33 shared prompt stems by a fixed hash order and one additional Hunyuan3D file from a [pinned 3D Arena snapshot](https://huggingface.co/datasets/3d-arena/3d-arena/tree/7ccea51c54a516056d45e089d0436b39dd7d8dd0/outputs). We verified input lengths and SHA-256 hashes. Edge counts exclude zero-area triangles and include duplicate faces. Our two readers agreed on both sets of metrics. Seam checks inspect up to 1,024 paired boundaries per file.

This is a fixed sample of exports. Different tessellations, texture choices and exporters affect the counts. The study cannot rank the generators or estimate how frequently AI creates broken geometry. We did not print these models or establish ground truth for every opening.

[Sampling and definitions](https://github.com/alphadl/mesh-repair-mcp/tree/main/benchmarks/generated) · [Original audit](https://github.com/alphadl/mesh-repair-mcp/actions/runs/51802791859) · [Second reader](https://github.com/alphadl/mesh-repair-mcp/actions/runs/51814423226) · [Recount the data](https://github.com/alphadl/mesh-repair-mcp/blob/main/benchmarks/generated/recount.py)

The next time a repair tool tells you it closed thousands of edges, ask for the same counts on the untouched input under both rules. Sometimes the most useful result is finding out why the file looked broken in the first place.
