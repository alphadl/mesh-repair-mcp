# Mesh Repair MCP

**A verification and repair layer for AI-generated 3D geometry.**

[See a mesh repair](./cases/) that closes a gap while preserving the bore, or compare four watertight STL exports against one drawing below.

[Open the demo](./index.html) · [15-second walkthrough](./mesh-repair-cad.mp4) · [Offline archive](./two-hole-plate-demo.zip) · [Source](https://github.com/alphadl/mesh-repair-mcp/tree/24291715f73277e97b051f8f320c731aeb09abd6/examples/plate_demo)

This branch hosts static assets only. The four synthetic STL files and the measured verdicts come from revision `24291715f73277e97b051f8f320c731aeb09abd6`. All geometry is embedded. To use the offline archive, extract it and open `open-me.html` in a browser. For your own files, run [the local checker](https://github.com/alphadl/mesh-repair-mcp/blob/v0.14.2/docs/cad.md).

## Read the original and copy verdicts

In Auto, use `status` for the requested result. A GLB pair requires `ready`, `export_verified=true`, `output_path` and `render_path`. Its `delivery_status` describes the input. [Decision guide](https://github.com/alphadl/mesh-repair-mcp/blob/v0.14.2/docs/compatibility.md) · [Compare two generated GLBs](https://liamding.cc/mesh-repair-mcp/generated-glb/)

The offline report includes an optional summary of counts and verdicts. Review it manually before [reporting an unexpected result](https://github.com/alphadl/mesh-repair-mcp/issues/new?template=mesh-report.yml). The form opens without your data. [Start contributing](https://github.com/alphadl/mesh-repair-mcp/contribute).

## Field notes and local sharing

- [1,000 generated GLBs](https://liamding.cc/mesh-repair-mcp/glb-1000/) covers 20 generators on 50 matched prompts outside the original study. 377 files passed both checks. 96 were already closed, 244 needed seam reconstruction and 37 passed after local crossing repair. [All outcomes](https://liamding.cc/mesh-repair-mcp/glb-1000/report.json) · [Reproduce the run](https://github.com/alphadl/mesh-repair-mcp/tree/main/benchmarks/glb1000)
- [100 AI-generated GLBs](https://liamding.cc/mesh-repair-mcp/100-models/) compares the same triangles with two different definitions of vertex identity. Inspect all 100 records.
- [Mesh repair skill](https://github.com/alphadl/mesh-repair-mcp/blob/main/docs/share.md) generates a separate local share directory. [Sample card](https://liamding.cc/mesh-repair-mcp/share/). Preview shape can be confidential. Use `--metrics-only` to omit it.

## Auto repair for textured GLBs in 0.14.2

[Run the sample](https://liamding.cc/mesh-repair-mcp/untangle/#try) · [中文示例](https://liamding.cc/mesh-repair-mcp/untangle/?lang=zh#try) · [Auto guide](https://github.com/alphadl/mesh-repair-mcp/blob/v0.14.2/docs/auto.md)

Use a new output directory. With uv installed, run `uvx --from 'mesh-repair-mcp[untangle]==0.14.2' mesh-repair auto model.glb --untangle --fix-image-types --out-dir checked`. Auto requests the matched geometry and render copies. The optional `--fix-image-types` corrects supported embedded image declarations without re-encoding the images.

For MCP, launch `uvx --from 'mesh-repair-mcp[untangle]==0.14.2' mesh-repair-mcp --auto` or use the same extra in Core or Full mode. Call `mesh_auto_repair` with an absolute `input_path`, `untangle=true` and optionally `fix_image_types=true`. Use `output_path` for closed geometry and `render_path` for appearance only when `status=ready` and `export_verified=true`. Otherwise hold delivery. The original stays untouched.

The [GLB workflow](https://github.com/alphadl/mesh-repair-mcp/blob/v0.14.2/docs/glb.md) remains available separately via `mesh_glb_audit` with `geometry_copy=true` and `untangle=true`. Use `geometry_copy.status` for that workflow. Review the [optional dependencies and licenses](https://github.com/alphadl/mesh-repair-mcp/blob/v0.14.2/docs/dependencies.md) before redistribution.

[Explore all 100 Auto results](https://liamding.cc/mesh-repair-mcp/untangle/) · [中文逐件查看](https://liamding.cc/mesh-repair-mcp/untangle/?lang=zh) · [Replay](https://github.com/alphadl/mesh-repair-mcp/blob/v0.14.1/benchmarks/generated/auto-glb.md) · [JSON](https://liamding.cc/mesh-repair-mcp/untangle/auto-glb-0.14.1.json)

The 0.14.1 stdio MCP run verified 56 geometry/render pairs. Eleven files needed local repairs, 25 needed only seam reconstruction, and 20 untextured TripoSG meshes were already closed. All 37 pairs from 0.14.0 matched byte for byte, including the review pair for 096. Auto withheld delivery on 44 files, including an inconclusive intersection check for 038.

The [096 checker](https://github.com/alphadl/mesh-repair-mcp/blob/v0.14.1/benchmarks/generated/096.md) proves an incompatibility specific to the original triangle connectivity and winding, with seams kept together, nondegenerate faces, no contact between disjoint edges and faces, displacement at most 0.1% of the original bounding box diagonal, and normal changes at most 30°. Remeshing falls outside this proof.

## Textured GLB self-intersection repair in 0.14.0

[Explore the 12 cases](https://liamding.cc/mesh-repair-mcp/untangle/0.14.0.html) · [中文实测](https://liamding.cc/mesh-repair-mcp/untangle/0.14.0.html?lang=zh) · [Replay and data](https://github.com/alphadl/mesh-repair-mcp/blob/v0.14.0/benchmarks/generated/untangle.md)

In a replay of the 12 GLBs blocked in 0.13, local repair cleared all 143 intersecting pairs and retained the original texture bytes, render indices and UVs. Eleven pairs passed. On file 096 the normal of face 38936 turned 43.13°, beyond the 30° limit. The 0.14.0 pair was held for review. The 25 pairs already accepted in 0.13 kept their original hashes. This was a regression test on models used in development.

## GLB seam recovery in 0.13.0

[Explore all 100 cases](https://liamding.cc/mesh-repair-mcp/seams/) · [中文结果](https://liamding.cc/mesh-repair-mcp/seams/?lang=zh) · [Small example](https://liamding.cc/mesh-repair-mcp/seams/report-en.html)

Run `mesh-repair glb model.glb --geometry-copy --out-dir pair` or set `geometry_copy=true` on `mesh_glb_audit`. Keep `render.glb` for appearance. Require `geometry_copy.status=ready` before using `geometry_copy.geometry_path`. The source keeps its own verdict. Optional `--fix-image-types` with the textures extra can produce a render-only correction.

25 of 37 seam candidates yielded verified geometry copies. 12 had self-intersections. The other 63 files were outside the screen. All 38 render copies matched their source pixels across seven Blender views per model. [Evidence](https://github.com/alphadl/mesh-repair-mcp/blob/v0.13.0/benchmarks/generated/geometry-0.13.0.json)

## Your own mesh in 0.14.2

[Choose a local command](./index.html#repair) · [中文命令](./index.html?lang=zh#repair) · [Blender recheck](https://github.com/alphadl/mesh-repair-mcp/blob/v0.14.2/docs/blender-user-asset.md)

Use `mesh-repair auto part.stl` to check a local model and try conservative cleanup. For missing faces, provide a trusted, closed reference with exactly matching geometry. The synthetic collar demonstrates the workflow. Save [before.obj](./gallery/cases/missing-collar/before.obj) and [after.obj](./gallery/cases/missing-collar/after.obj) in the same directory. Here the second file acts as the known target.

```sh
uvx --from mesh-repair-mcp==0.14.2 mesh-repair auto before.obj --reference after.obj --inspect-only
uvx --from mesh-repair-mcp==0.14.2 mesh-repair auto before.obj --reference after.obj --restore-missing
```

Run the commands separately. The first correctly fails the closed mesh check (exit 1) without saving a mesh. The second requests the missing faces on existing vertices. [View the restoration report](./auto/collar-en.html) · [中文补面报告](./auto/collar-zh.html). Check the resulting report and require `export_verified=true` and an output path before using a repaired copy. Keep `needs_review` cases pending. The archived [bridge experiment](./cases/) used a different procedure.

## Strict replay in 0.10.0

[Inspect all 33 copies](./verification/#strict) · [Check the face IDs](./auto/bracket-en.html) · [41 bracket edits](./auto/bracket-faces.csv)

The strict geometry checks accepted 6 copies, flagged 16 for review and failed 11. Eight copies advanced to intersection testing. Two remained unresolved at the selected tolerance. The same copy hashes as 0.9.0 were used. See [raw data](./verification/strict-0.10.0.json).

## GLB review copies in 0.9.0

[Review results and limits](./verification/#review) · [中文复核结果](./verification/?lang=zh#review) · [0.9.0 review records](./verification/review-0.9.0.json) · [0.8.1 repair records](./verification/repair-0.8.1.json)

Use a fresh output directory. This command requests a separate copy with zero-area triangles and subsequent same-winding index duplicates removed. It preserves seams, textures and opposite winding. Inspect `candidate.path` and `candidate.residual_risks` in `review/report.json`. If no copy was written, check `withheld_reason`.

```sh
mesh-repair glb model.glb --review --out-dir review
```

中文报告可使用 `mesh-repair glb model.glb --review --out-dir review --lang zh`。请选择全新的输出目录。复核副本可能仍有拓扑问题，交付前需另行运行严格检查。

In scripted calls to `mesh_glb_audit`, 33/33 targeted cleanups passed independent verification with `review=true`, compared with 8/33 under the older repair policy. The tool left 8/8 controls alone. Of the 33 copies, 25 retained warnings and 0 received `delivery_status=ready`. Review mode cannot approve delivery. These counts measure tool coverage on a fixed set of GLBs. Agent trials are reported separately.

[A separate strict run](./verification/strict-0.9.0.json) checked all 33 copies by SHA-256. It marked 22 for review and failed 11. Eight passed the initial edge and vertex-link checks, but their intersection searches were inconclusive.

## Paired cleanup of whole GLBs

[Whole-file comparison](./verification/#whole-agents) · [中文](./verification/?lang=zh#whole-agents) · [All 41 pairs](./verification/whole-agents.json)

Across 82 fresh Codex contexts, Python passed 33/33 targeted index repairs and Python with optional Full MCP passed 33/33. The connected agents made no MCP tool calls and solved the tasks in Python. The task covered index cleanup only.

## When agents used the repair tools

[Full and Auto results](./verification/#adoption) · [中文](./verification/?lang=zh#adoption) · [Task records](./verification/repair-adoption.json)

In a Full client that displayed the server's startup guide, verified STL deliveries matching the tool output rose from 0/3 to 3/3. Both arms made 12/12 correct decisions. The same three STL tasks also appear in two other comparisons. The 0.9.0 server includes startup guidance for Full and GLB clients.

## Paired agent trial · 0.8.1

[Python vs Python + Full MCP](./verification/#paired) · [中文](./verification/?lang=zh#paired) · [Task scores and tool traces](./verification/paired-0.8.1.json)

Both arms scored 12/12 across 24 fresh Codex contexts. The MCP arm submitted fewer Python characters and ran more snippets. The comparison covers one set of small, matched inputs. It provides no token or cost estimate.

## Strict GLB checks

[Explore 100 complete GLBs and 12 delivery tasks](./verification/) · [中文](./verification/?lang=zh) · [Study data](./verification/study.json) · [Sample report](./verification/sample-en.html) · [中文报告](./verification/sample-zh.html)

Try [the textured GLB](./verification/textured.glb) or run `mesh-repair glb asset.glb --strict --out-dir audit` with the installed package. Use a fresh output directory and open `audit/report.html`. Compare the original indices with vertices grouped by exact position before deciding whether to weld. The [GLB guide](https://github.com/alphadl/mesh-repair-mcp/blob/v0.14.2/docs/glb.md) explains the optional index cleanup and readback checks.

The 0.8.0 study records self-intersection searches separately from the GLB command. Its public repair targets appeared in other inputs, so the agent results are regression evidence only. The 12 controlled tasks score the agents’ saved files and decisions to withhold delivery. The [original audit](./generated/) includes a separate repair comparison on 256-triangle patches.

## CAD workflows in 0.6.0

[SolidCraft replay](./solidcraft/) · [Desktop launcher](./solidcraft/mesh-repair-view-setup.zip) · [Workshop panel](https://workshop.solidcraft.io/plugin/alphadl/mesh-check-viewer) · [Download designs, exports and checks](./solidcraft/plate-replay.zip)

Mesh Repair MCP 0.6.0 checked both the default and compact exports of a two-hole plate from SolidCraft 0.68.0. Each pair measures 40.08 mm before correction and 40.00 mm after. The [default run](./solidcraft/trace.json) and [compact run](./solidcraft/compact/trace.json) list the exact STL hashes. The video shows the original compact run with 0.5.0.

- [FreeCAD](https://github.com/alphadl/mesh-repair-mcp/tree/main/examples/freecad/) checks an export from a single selected solid and keeps the report next to the STL.
- [CadQuery](https://github.com/alphadl/mesh-repair-mcp/tree/main/examples/cadquery/) checks hole spacing in exports with identical part volumes and bounding boxes.
- [build123d](https://github.com/alphadl/mesh-repair-mcp/tree/main/examples/build123d/) checks how tessellation changes the minimum clearance for a straight pin.

## Auto repair · 0.14.2

[Choose a client](./auto/) · [中文](./auto/?lang=zh) · [Try the sample models](./auto/sample-parts.zip)

The launchers, editor links and Claude Desktop bundle use [Mesh Repair MCP 0.14.2](https://pypi.org/project/mesh-repair-mcp/0.14.2/). To rebuild, install the [release](https://github.com/alphadl/mesh-repair-mcp/releases/tag/v0.14.2) and run `python scripts/build_auto_page.py NEW_FOLDER` from its source checkout.

## Client setup

[Choose a client](./install/) · [中文](./install/?lang=zh)

The setup page and Claude Desktop extension use the 0.14.2 server.
Refresh the page from `docs/install/index.html` and run
`python scripts/build_mcpb.py --out PATH_TO_PAGES/install/mesh-repair-mcp.mcpb`
from the source checkout. Verify the links and regenerate `SHA256SUMS` before publishing.

## 3D mesh comparisons

[Explore 32 models side by side](./gallery/) · [Offline gallery, models and recipes](./gallery/mesh-repair-gallery.zip) · [Rebuild from source](https://github.com/alphadl/mesh-repair-mcp/tree/9752cae9d67f883eaafc85e0e2b4bf992e77e93f/examples/visual_gallery)

Extract the ZIP and open `index.html`. The viewer runs locally. Each pair has a separate input and output OBJ and a recipe. The two native-only fixtures contain inputs and parameters only.

## CAD verification and browser tools

[Try an STL locally](./playground/) · [Compare six exports](./integrations/) · [Review all 30 synthetic cases](./benchmark/)

The browser inspects STL topology. For drawing checks, freeze a [plate plan](https://github.com/alphadl/mesh-repair-mcp/blob/v0.14.2/docs/intent.md) and recheck the actual saved export.

[Vidimus · Mesh Repair & CAD Gate](https://vidimus.run/engines/alphadl/mesh-repair) hosts Mesh Repair MCP in the cloud. The [two-hole plate and cloud results](./cases/#vidimus) show how the same repaired OBJ passed a 30.00 mm spacing target and failed a 30.50 mm target at ±0.05 mm tolerance.

The [Robotics Agent Skills community guide](https://github.com/arpitg1304/robotics-agent-skills/blob/main/skills/isaac-sim/references/assets-and-import.md#check-stl-scale-before-conversion) shows how to check the scale of a gripper adapter STL before importing it into Isaac Sim.

[SolidCraft Fine STL and DFM](./cases/#vidimus) covers a 12,052-triangle plate with 133/132 rim samples. Local 0.11.1 passed the complete drawing and reference checks. The hosted 0.11.0 worker required review. DFM measured a 4.00 mm sampled minimum wall on the hosted repair copy with the same SHA-256.

## Vertex links in 0.12.0

[Inspect two cubes sharing one corner](./verification/#vertex-links) or [browse all 100 files](./100-models/#vertex-links). The second view groups equal XYZ coordinates for inspection only.
