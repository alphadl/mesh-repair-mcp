# Mesh Repair MCP

<!-- mcp-name: io.github.alphadl/mesh-repair-mcp -->

[![PyPI v0.14.1](https://img.shields.io/badge/PyPI-v0.14.1-2463A1?logo=pypi&logoColor=white)](https://pypi.org/project/mesh-repair-mcp/0.14.1/)
[![Main branch CI](https://github.com/alphadl/mesh-repair-mcp/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/alphadl/mesh-repair-mcp/actions/workflows/test.yml)
[![Official MCP Registry listing for io.github.alphadl/mesh-repair-mcp](https://img.shields.io/badge/MCP-Registry-16665B)](https://registry.modelcontextprotocol.io/?q=mesh-repair-mcp)
[![Mesh Repair MCP STL Check on GitHub Marketplace](https://img.shields.io/badge/Marketplace-2088FF?logo=github&logoColor=white)](https://github.com/marketplace/actions/mesh-repair-mcp-stl-check)
[![Glama TDQS grade A for the five Core tool definitions](https://img.shields.io/badge/Glama_TDQS-A-15803D)](https://glama.ai/mcp/servers/alphadl/mesh-repair-mcp#tool-definition-quality)
[![Mesh Repair MCP core, CLI and server use the MIT license](https://img.shields.io/badge/Core_license-MIT-475569)](LICENSE)
<br>
[![Companion nodes listed in ComfyUI-Manager](https://img.shields.io/badge/ComfyUI--Manager-Listed-6366F1)](https://github.com/Comfy-Org/ComfyUI-Manager/pull/3797)
[![Vidimus Cloud — 10 uncached calls on synthetic meshes with v0.11.0](https://img.shields.io/badge/Vidimus-Cloud_tested-4F46B0)](https://liamding.cc/mesh-repair-mcp/cases/#vidimus "10 uncached Vidimus Cloud calls on synthetic meshes with v0.11.0")
[![Repair verified by reopening the exported STL in Blender 4.3.2](https://img.shields.io/badge/Blender-4.3.2_tested-C35A16)](docs/blender-user-asset.md#open-cascade-propeller)
[![1,000 GLBs from 20 generators](https://img.shields.io/badge/GLB_benchmark-1%2C000-087F8C)](https://liamding.cc/mesh-repair-mcp/glb-1000/)
[![288,379,184 input triangles across 1,000 GLBs](https://img.shields.io/badge/Triangles-288.4M-087F8C)](benchmarks/glb1000/report.json)
[![CAD acceptance tested with three MCP clients and seven cases each](https://img.shields.io/badge/CAD-3_clients_%C3%97_7_cases-2563EB)](examples/integrations/cad_acceptance/README.md)

**AI can generate a 3D model. Can you trust the exported file?**

Check a model locally, repair a copy and reopen it to verify the saved geometry. Supply a drawing to catch errors a watertight mesh can hide.

[**Try an STL in your browser**](https://liamding.cc/mesh-repair-mcp/playground/) · [**Repair my model**](#repair-your-own-model) · [**Add to my agent**](#one-skill) · [中文](https://liamding.cc/mesh-repair-mcp/?lang=zh)

[![Six measured mesh comparisons. A hollow collar goes from 96 open edges to zero while keeping its bore. Other cases show winding, smoothing, simplification, debris removal and hole filling.](docs/images/comparisons/repairs.gif)](https://liamding.cc/mesh-repair-mcp/gallery/)

*The collar gets 96 missing triangles back from an approved reference. Its center bore stays open.* [Rotate 32 pairs](https://liamding.cc/mesh-repair-mcp/gallery/) · [View a share card](https://liamding.cc/mesh-repair-mcp/share/)

**[1,000 GLBs, 20 generators, the same 50 prompts](https://liamding.cc/mesh-repair-mcp/glb-1000/)**

We ran Auto on 288,379,184 triangles from 3D Arena, including Hunyuan3D-2.1, TRELLIS.2, TripoSG and TripoSR. **377 files passed both geometry and render checks.** Of these, 96 were already closed, 244 needed seam reconstruction without moving vertices and 37 passed after local crossing repair.

[Why an owl with zero crossings stayed in review](https://liamding.cc/mesh-repair-mcp/glb-1000/#file-044) · [See results by generator](benchmarks/glb1000/#per-generator-counts) · [Recount all 1,000 files](benchmarks/glb1000/recount.py)

[Original 100-file study](docs/100-models.md) · [Why 366,469 boundary edges disappeared](https://liamding.cc/mesh-repair-mcp/100-models/) · [What changed at non-manifold vertices](docs/100-models.md#vertex-links)

<a name="repair-your-own-model-in-011"></a>

## Repair your own model

Start with a local STL, plain triangle OBJ or geometry NPZ. Auto keeps the original and writes an offline report. By default it cleans up duplicate or degenerate faces and corrects winding. Open edges stay open.

```sh
uvx --from mesh-repair-mcp==0.14.1 mesh-repair auto part.stl
```

**New in 0.14.1** · [Repair local GLB crossings in Auto](docs/auto.md#static-glb-files). In a [100-file MCP replay](benchmarks/generated/auto-glb.md), 56 pairs passed. Twenty inputs were already closed, 25 needed seam reconstruction and 11 passed after local repair. On the 12 textured models blocked by self-intersections, all 143 crossing pairs cleared. [One model needs a different repair](benchmarks/generated/096.md). [中文验收](https://liamding.cc/mesh-repair-mcp/untangle/?lang=zh)

**Have an approved copy of the same solid?** Compare against it first. Only request restoration if the missing triangles belong in your part.

```sh
uvx --from mesh-repair-mcp==0.14.1 mesh-repair auto damaged.stl --reference approved.stl --inspect-only
uvx --from mesh-repair-mcp==0.14.1 mesh-repair auto damaged.stl --reference approved.stl --restore-missing
```

The second command requires exactly matching vertex positions and retained triangles. It checks the reference, the repaired geometry and the reopened export. A changed triangulation, an incomplete intersection search or a sampled-only bound blocks delivery. In MCP, pass `reference_path` and explicitly set `restore_missing=true` for this operation.

[Try both files](https://liamding.cc/mesh-repair-mcp/#repair) · [96 restored faces, through-bore intact](https://liamding.cc/mesh-repair-mcp/auto/collar-en.html) · [Use your own reference](docs/auto.md#restore-known-missing-faces) · [Recheck in Blender](docs/blender-user-asset.md) · [中文指南](docs/cad-zh.md)

For a repair without a reference, [run the Open CASCADE propeller through Blender](docs/blender-user-asset.md#open-cascade-propeller). Auto removed one degenerate triangle from the original sample. Blender 4.3.2 reopened a closed, consistently oriented copy with 7,374 faces.

[What changed for `needs_review`](docs/intersections.md#what-can-clear-a-review-in-011) · A 147,456-face collar now completes the intersection check under the same two-million face-box limit. The search uses additional internal box tests. Unresolved contacts still require review.

See [which formats your installation supports](docs/dependencies.md), [which triangles intersect](docs/intersections.md) and [which faces changed](docs/face-changes.md). Try the [bracket report](https://liamding.cc/mesh-repair-mcp/auto/bracket-en.html) to trace edits back to the original file.

## One skill

[Install uv](https://docs.astral.sh/uv/) and use a compatible Agent Skills client with Node.js:

```sh
npx skills add alphadl/mesh-repair-mcp --skill mesh-repair
```

Try `/mesh-repair part.stl` in Claude Code or `$mesh-repair part.stl` in Codex. The same runner handles plain triangle OBJ, geometry NPZ and static GLB. No MCP configuration is needed. [Manual install, privacy and CLI](docs/share.md) · [Existing MCP clients](#connect-an-mcp-client)

The **skill** adds a local `share/` folder to the normal Auto report. Open `share/index.html` to save a PNG or GIF and copy the Markdown summary. Paths and source filenames stay out of the card. Use `--metrics-only` to hide the shape. Review before sharing. The full report stays private.

## Check a generated GLB

**Two cats, one verified repair.** Hunyuan3D and TRELLIS.2 both produced a cat with zero boundary edges after grouping matching positions. Only one passed. [Compare the two files](https://liamding.cc/mesh-repair-mcp/generated-glb/) or [replay four real GLBs on CPU](docs/generated-glb-workflows.md).

Choose the output that fits the task. Use a fresh directory for each run.

| Goal | Command | What to look for |
| --- | --- | --- |
| Inspect without changing geometry | `mesh-repair glb model.glb` | Open the HTML report and compare seams with indexed boundaries. |
| Clean indices on a review copy | `mesh-repair glb model.glb --review` | Check `candidate.path` and `candidate.residual_risks`. Existing boundaries may remain. |
| Recover exact UV or normal seams | `mesh-repair glb model.glb --geometry-copy` | Keep `render.glb` for appearance. Use `geometry.glb` only if `geometry_copy.status` is `ready`. |
| Repair local crossings on a copy | `mesh-repair glb model.glb --geometry-copy --untangle` | Install the optional [untangle extra](docs/glb.md#repair-local-crossings). Keep review-only files out of automatic delivery. |
| Require closed geometry | `mesh-repair glb model.glb --strict` | Require `delivery_status=ready`. Check appearance and intended use separately. |

[Review mode](docs/glb.md#make-an-index-cleanup-copy-for-review) keeps the original file intact. It can preserve embedded WebP textures and split UVs while dropping zero-area faces and same-winding index duplicates. It never certifies delivery.

Try a textured sample with [uv](https://docs.astral.sh/uv/getting-started/installation/). No model download, Blender or API key is required.

```sh
uvx --from mesh-repair-mcp==0.14.1 mesh-repair glb-demo --out glb-demo
```

Try the included split-seam model. The command checks every pair of boundary edges, then checks the saved geometry for vertex defects and self-intersections.

```sh
uvx --from mesh-repair-mcp==0.14.1 mesh-repair glb glb-demo/seam.glb --geometry-copy --out-dir pair
```

With MCP, set `geometry_copy=true` on `mesh_glb_audit`. Check the nested verdict before using either path. The [guide](docs/glb.md#recover-a-closed-geometry-copy) explains how to handle a withheld copy or correct a mislabeled JPEG or PNG.

Try the included textured model with three crossing pairs. This step uses the optional solver. It moves nearby vertices together across UV seams and rechecks both saved files.

```sh
uvx --from 'mesh-repair-mcp[untangle]==0.14.1' mesh-repair auto glb-demo/crossing.glb --untangle --out-dir checked
```

For MCP, start the server with the [untangle extra](docs/auto.md#static-glb-files). Call `mesh_auto_repair` with `input_path` and `untangle=true`. Add `fix_image_types=true` for mislabeled embedded JPEGs or PNGs. Only use `output_path` (closed geometry) and `render_path` (textured view) when `status=ready` and `export_verified=true`. Keep review files out of automatic delivery.

The dedicated `mesh_glb_audit` tool still requires both `geometry_copy=true` and `untangle=true`. See [limits and measurements](docs/glb.md#repair-local-crossings) and [six-view Blender checks](benchmarks/generated/untangle.md).

Open **`glb-demo/review/report.html`** to inspect `glb-demo/textured.glb`. For your own static GLB, use a fresh report directory.

```sh
uvx --from mesh-repair-mcp==0.14.1 mesh-repair glb model.glb --strict --out-dir review
```

Read **`delivery_status`** in `review/report.json`. Only `ready` clears the strict closed-geometry checks. Two shells can pass the index checks (`status: pass`) and still intersect. Incomplete searches never clear this gate. Check appearance in your renderer.

[Two cubes touching at a corner](https://liamding.cc/mesh-repair-mcp/verification/#vertex-links) have no boundary or overfull edges. Grouping identical positions reveals one non-manifold vertex. In [9 of 100 GLBs](https://liamding.cc/mesh-repair-mcp/100-models/#vertex-links), the total fell even as new defects appeared. Check `introduced_nonmanifold_vertices` alongside both totals.

[Example report](https://liamding.cc/mesh-repair-mcp/verification/sample-en.html) · [Formats and exit codes](docs/glb.md) · [100-file study](https://liamding.cc/mesh-repair-mcp/verification/) · [中文实测](https://liamding.cc/mesh-repair-mcp/verification/?lang=zh) · [Try the CAD demo](#try-the-plate)

## Try it with your agent

Install once with Python 3.10+ in your project environment. Pick the GLB profile for a single tool, `mesh_glb_audit`.

```sh
python -m pip install mesh-repair-mcp
mesh-repair setup codex --mode glb
```

> Clean the indices of model.glb on a copy for review. Preserve the textures and seams, then show what changed and which risks remain.

For a closed-solid requirement, request strict verification instead. The server rejects simultaneous `review` and `strict` requests.

For a conservative cleanup from the terminal, run `mesh-repair auto model.glb`. It requests strict checks and removes only repeated-index triangles or same-winding duplicates on supported single-primitive assets. It never welds UV seams. Add `--inspect-only` to skip cleanup. [GLB guide](docs/glb.md) · [Auto for STL and OBJ](docs/auto.md)

**CAD setup** · [Install in Cursor][cursor-install] · [Install in VS Code][vscode-install] · [Other clients](https://liamding.cc/mesh-repair-mcp/install/) · [中文安装](https://liamding.cc/mesh-repair-mcp/install/?lang=zh)

[cursor-install]: https://cursor.com/install-mcp?name=mesh-repair-mcp&config=eyJjb21tYW5kIjoidXZ4IiwiYXJncyI6WyJtZXNoLXJlcGFpci1tY3BAMC4xNC4xIiwiLS1jYWQiLCItLXdvcmtzcGFjZSIsIn4vLm1lc2gtcmVwYWlyLXdvcmtzcGFjZSJdfQ%3D%3D
[vscode-install]: https://vscode.dev/redirect/mcp/install?name=mesh-repair-mcp&config=%7B%22type%22%3A%22stdio%22%2C%22command%22%3A%22uvx%22%2C%22args%22%3A%5B%22mesh-repair-mcp%400.14.1%22%2C%22--cad%22%2C%22--workspace%22%2C%22~%2F.mesh-repair-workspace%22%5D%7D

<a name="connect-a-blender-or-mesh-agent"></a>

## Connect an MCP client

Choose one mode per project. Replace `codex` with `claude`, `cursor` or `vscode` as needed. [Setup and upgrades](docs/clients.md#upgrade-a-project-or-change-its-mode)

| Task | Mode | Tools | Project setup |
| --- | --- | ---: | --- |
| Inspect a static GLB or request a checked copy | **GLB** | 1 | `mesh-repair setup codex --mode glb` |
| Check an STL, geometry NPZ or plain triangle OBJ and request a report | **Auto** | 2 | `mesh-repair setup codex --mode auto` |
| Inspect, stage, compare and deliver a CAD candidate | **CAD** | 4 | `mesh-repair setup codex --mode cad` |
| Use Auto reports and staged CAD delivery in one agent session | **Core** | 5 | `mesh-repair setup codex --mode core` |
| Edit preview sessions, advanced assets or Blender scenes | **Full** | 48 | `mesh-repair setup codex --mode full` |

For GLB requests over MCP choose GLB or Full. [Tool reference](docs/tools.md) · [Illustrated examples](docs/tool-examples.md)

For a hosted MCP option, use [Vidimus · Mesh Repair & CAD Gate](https://vidimus.run/engines/alphadl/mesh-repair). The engine processes meshes in the cloud. Only send files you can share with Vidimus.

**[SolidCraft Fine STL → Mesh Repair → DFM](examples/solidcraft/fine.md)** · One bore had 133 vertices at one end and 132 at the other. The local 0.11.1 check verified both ends at 30.00 mm spacing after repair. Vidimus DFM measured a 4.00 mm sampled minimum wall on the byte-identical copy. The hosted 0.11.0 bore check still required review.

<details>
<summary>More clients, CAD integrations and Blender setup</summary>

| Use it in | Get started |
| --- | --- |
| Cursor or VS Code | [Review the CAD settings](docs/clients.md) in your editor. |
| Codex | [Open Codex setup](https://liamding.cc/mesh-repair-mcp/install/#codex) to review a prefilled request or copy the terminal command. |
| Claude Code | [Copy the project command](https://liamding.cc/mesh-repair-mcp/install/#claude-code) and run it in your CAD folder. |
| Claude Desktop | [Download the .mcpb extension](https://liamding.cc/mesh-repair-mcp/install/mesh-repair-mcp.mcpb) and [choose your export folder](docs/desktop.md). |
| GitHub Copilot CLI | [Load the Core plugin](plugins/mesh-repair-core/) from a checkout and use `verify-mesh` to check an STL against a drawing. |
| MCP Python SDK, smolagents or Google ADK | [Run seven CAD delivery cases](examples/integrations/cad_acceptance/) through a local server. Check the saved STLs and see why a successful tool call can still block delivery. |
| Blender | [Install the native extension](blender/README.md) to inspect the active mesh and fix face winding on a copy. With the MCP server, [patch one opening with Full mode](docs/tools.md#cap-one-opening) and [reopen the review copy](examples/README.md#patch-a-triangular-hole-in-blender). |
| FreeCAD | [Check a selected solid with a macro](examples/freecad/). |
| CadQuery | [Compare a CAD inspection with the exported STL](examples/cadquery/). |
| build123d | [Measure pin clearance after tessellation](examples/build123d/). |
| SolidCraft desktop | [Try two sample checks](https://liamding.cc/mesh-repair-mcp/solidcraft/#desktop), [edit the Workshop plate](https://workshop.solidcraft.io/model/alphadl/parametric-two-hole-mounting-plate) or [run both MCP servers](examples/solidcraft/#run-both-mcp-servers-locally). View the latest desktop result in [Mesh Check Viewer](https://workshop.solidcraft.io/plugin/alphadl/mesh-check-viewer). |
| ComfyUI | Search for **ComfyUI Mesh Repair** in [ComfyUI-Manager](https://github.com/Comfy-Org/ComfyUI-Manager) or open the [Comfy Registry listing](https://registry.comfy.org/publishers/alphadl/nodes/comfyui-meshrepair). [Install the nodes](https://github.com/alphadl/ComfyUI-MeshRepair#install) to inspect and clean generated meshes before UV mapping and texturing. [Try the demo without a model or GPU](https://github.com/alphadl/ComfyUI-MeshRepair#workflow) or [reproduce the UV and GLB checks](https://github.com/alphadl/ComfyUI-MeshRepair/blob/main/examples/hunyuan21.md#reproduce-the-cpu-checks). |
| Python or terminal | [Install from PyPI](https://pypi.org/project/mesh-repair-mcp/) or [run the sample with uvx](#try-the-plate). |

**SolidCraft desktop compatibility** · The **Send to App** picker issue was fixed upstream in [PR #35893](https://github.com/tangency-labs/solidcraft/pull/35893). On older builds where the selected launcher still appears as `<program>` or is added as a custom slicer, stop and use the [documented macOS workaround](examples/solidcraft/desktop/#macos-picker-workaround) until the fix is included in your installed release.

Codex, Claude Code, Cursor and VS Code need [uv](https://docs.astral.sh/uv/getting-started/installation/) on your PATH. If an app link is blocked, [copy the settings](https://liamding.cc/mesh-repair-mcp/install/). For guided checks, choose the [Codex or Claude Code plugin](docs/plugins.md) instead.

For a saved Blender scene, include the path to your Blender executable.

```sh
mesh-repair mcp-config --full --workspace mesh-work --blender /absolute/path/to/blender
```

If your client uses a setup form, copy the printed Blender environment setting as well. To repair one opening, select the object, inspect its boundary loops, patch the intended loop on a branch and compare with the original. The walkthrough includes the permissions and arguments for each call. [Cap one opening](docs/tools.md#cap-one-opening) · [Runnable MCP example](examples/repair_triangular_hole.py)

</details>

## Try the plate

All four sample STLs are watertight. Only one matches the two-hole drawing. Run the checker locally in a fresh directory or [open it in Colab](https://colab.research.google.com/github/alphadl/mesh-repair-mcp/blob/main/examples/plate_demo/quickstart.ipynb).

```sh
uvx --from mesh-repair-mcp==0.14.1 mesh-repair cad-demo --out plate-demo
```

Open `plate-demo/report.json`. Expect one `ready` and three `failed` verdicts for a missing, shifted or undersized hole. The bore check covers straight circular through-holes along Z on a flat plate. [Drawing requirements](docs/cad.md) · [中文指南](docs/cad-zh.md) · [Try your STL in the browser](https://liamding.cc/mesh-repair-mcp/playground/) · [30-case benchmark](https://liamding.cc/mesh-repair-mcp/benchmark/)

### Give an agent four CAD tools

With CAD mode selected, try this prompt.

> Check plate-demo/offset.stl against plate-demo/plate.json with mesh_check. Show the measured hole spacing and identify the CAD parameter to correct. Keep the STL unchanged.

### Catch a wrong hole and regenerate the part

In the [two-bore plate loop](docs/intent.md), correcting the source parameter changes the spacing from **40.50 mm (blocked)** to **40.00 mm (accepted)**. Automatic regeneration covers this recipe only. For other parts, revise the CAD source and check a new export. [Interactive spacing example](https://liamding.cc/mesh-repair-mcp/spacing.html)

### Run your first repair

For a single STL, [Auto mode](docs/auto.md) exposes just the check and repair tools. Full and GLB profiles return a short guide in `initialize.instructions`. Show it to the agent if your client supports it. A read-only `mesh_check` can offer a `repair_option` for eligible STL or NPZ defects. Use it only for requested repairs, keep the original constraints and require a verified export. For eligible GLBs, `mesh_glb_audit` can offer `review_option` after inspection. Neither suggestion runs automatically.

[Download the sample parts](https://liamding.cc/mesh-repair-mcp/auto/sample-parts.zip), unpack them and run this in the sample folder.

```sh
uvx --from mesh-repair-mcp==0.14.1 mesh-repair auto bracket.stl --contract drawing.json
```

Open `bracket-review/report.html`. Compare the [verified bracket](https://liamding.cc/mesh-repair-mcp/auto/bracket-en.html) with the [blocked export](https://liamding.cc/mesh-repair-mcp/auto/offset-en.html). Without a drawing this workflow checks geometry alone.

## Check an STL in GitHub Actions

After checkout and CAD export on a Linux runner with Python 3.10+ and `venv`, add this step. Use [plate.json](examples/cad/plate.json) as a starting point and set the dimensions and tolerances from your own drawing.

```yaml
- name: Verify the exported plate
  id: plate
  uses: alphadl/mesh-repair-mcp@58281194b16fb80daf214120dcb369423475f0b9
  with:
    stl: out/plate.stl
    contract: cad/plate.json
```

Pin the action to a reviewed commit SHA for production. The pinned action above installs Mesh Repair MCP 0.14.1 in a temporary environment, prints the JSON verdict and fails on `failed`, `needs_review` or an error. Omit `contract` for basic solid checks without drawing dimensions. [Check limits and exit codes](docs/cad.md)

Open the job summary to see drawing targets, measured values and deviations. The action uploads HTML and JSON reports for seven days even when verification blocks delivery. Set `upload: 'false'` for local reports only. To include recoverable model geometry in an interactive offline view, opt in with `preview: 'true'`. [Report examples and outputs](docs/action.md)

The [pinned action](https://github.com/alphadl/mesh-repair-mcp/blob/58281194b16fb80daf214120dcb369423475f0b9/action.yml) supports the multi-level straight walls in the [default SolidCraft exports](examples/solidcraft/#compare-two-tessellations).

## Repair coverage

- **[Texture and geometry replay](benchmarks/generated/README.md#seam-reconstruction-in-013)**. The 25 closed copies kept all 2,020,648 triangles at the same coordinates. All 38 render copies, including 13 with image declaration corrections alone, matched the original pixels in [seven Blender views per model](benchmarks/generated/README.md#additional-views-and-independent-geometry-checks). Four inputs were already thin sheets. Check the intended shape separately. [Per-file evidence](benchmarks/generated/geometry-0.13.0.json)
- **[100 unmodified GLBs](benchmarks/generated/study.json)**. In 52 files, grouping identical coordinates removed all boundary edges. Ten of those also gained non-manifold edges. The scoped audit yielded 21 passes, 44 reviews, 27 unresolved defects and 8 checked copies. Source hashes stayed unchanged. These files lack ground truth for general repair success.
- **[Intersection search](docs/intersections.md)**. At 20 seconds per file, the indexed search completed 34/100 searches, up from 0/100 with the scalar search. Timeouts rose from 16 to 23. A completed search may still be inconclusive.
- **[0.10.0 strict replay](https://liamding.cc/mesh-repair-mcp/verification/#strict)**. On 33 byte-identical review copies, **6** cleared the separate strict geometry checks, **16** still needed review and **11** failed. Of the 8 reaching intersection testing, 2 remained unresolved at the chosen tolerance. Earlier checks stopped the other 25. All 264 removed faces were traced back to source triangles. [Scope and reproduction](docs/intersections.md#strict-replay-on-identical-glb-copies-in-010).
- **[0.9.0 review copies](https://liamding.cc/mesh-repair-mcp/verification/#review)**. On the same 41 files, scripted `review=true` verified **33/33** targeted cleanups and left all **8/8** controls unchanged. The older conservative request produced **8/33**. All **25** additional copies retained warnings. [Separate strict checks](https://liamding.cc/mesh-repair-mcp/verification/strict-0.9.0.json) returned 22 `needs_review`, 11 `failed` and zero `ready`. [Protocol and separate 16-attempt pilot](docs/agent-evaluation.md#review-copies-in-090).
- **[41 original GLBs, 82 independent attempts](https://liamding.cc/mesh-repair-mcp/verification/#whole-agents)**. Both arms passed **33/33** targeted index cleanups and preserved **8/8** controls. Agents with Full MCP access made **zero tool calls** and edited the files in Python. A separate scripted run of the GLB tool returned **8/33** verified review copies under its narrower write policy. [Protocol](docs/agent-evaluation.md#paired-cleanup-of-whole-glbs) · [Per-file results](benchmarks/agent_delivery/whole-agents.json)
- **[When agents chose MCP repairs](https://liamding.cc/mesh-repair-mcp/verification/#adoption)**. In a Full client that showed the new startup guide, verified deliveries matching MCP outputs went from **0/4 to 4/4** (three STLs and one GLB). Both sides scored **12/12**. Calls rose from 4 to 28. Revising tool descriptions and check results alone left matches at 0/4. These small comparisons reuse one sample. [Methods and limits](docs/agent-evaluation.md#choosing-a-repair-tool) · [Task records](benchmarks/agent_delivery/repair-adoption.json)
- **[Python vs Python + MCP](https://liamding.cc/mesh-repair-mcp/verification/#paired)**. Both scored **12/12** in one paired trial with 24 fresh Codex contexts. The MCP arm submitted 33.8% fewer Python characters but ran more snippets (61 vs 48). It used 17 STL checks and two GLB audits. [Methods and limits](docs/agent-evaluation.md) · [Per-task data](benchmarks/agent_delivery/paired-0.8.1.json)
- **[Blender fixtures](examples/advanced/benchmark_cases.json)**. All 17 matched expected behavior. Actual geometry verdicts were 14 `needs_review` and 3 `failed`. [Evaluate your own assets](docs/asset-evaluation.md) · [Inspect UVs and materials](docs/attribute-audit.md)

<a name="reproducible-cases"></a>

## Before and after

[Rotate 32 pairs in 3D](https://liamding.cc/mesh-repair-mcp/gallery/) · [Download models, recipes and viewer](https://liamding.cc/mesh-repair-mcp/gallery/mesh-repair-gallery.zip) · [Reproduce the comparisons](examples/visual_gallery/README.md)

<details>
<summary>16 measured comparisons, from the hollow collar to a voxel joint</summary>

Select a pair to **rotate both models together**, switch views or cut a section. Try the hollow collar first. Closing the outside is easy to see. Look through the center to check that the bore survived.

Orange marks the input feature and teal marks the result. Each pair uses one camera and scale. For the two plates, the author corrected the CAD source and exported again. `mesh_check` only measures the files.

| Repair and clean | Check and reshape |
| --- | --- |
| <a name="reconnect-a-hollow-collar"></a>[<img src="docs/images/comparisons/missing-collar.png" width="432" alt="Reconnect a hollow collar. 96 open edges → 0 open edges.">](https://liamding.cc/mesh-repair-mcp/gallery/#missing-collar)<br>**[Reconnect a hollow collar](https://liamding.cc/mesh-repair-mcp/gallery/#missing-collar)**<br>96 open edges → 0 open edges | [<img src="docs/images/comparisons/plate-spacing.png" width="432" alt="Correct the hole spacing. 40.50 mm → 40.00 mm.">](https://liamding.cc/mesh-repair-mcp/gallery/#plate-spacing)<br>**[Correct the hole spacing](https://liamding.cc/mesh-repair-mcp/gallery/#plate-spacing)**<br>40.50 mm → 40.00 mm |
| [<img src="docs/images/comparisons/propeller-winding.png" width="432" alt="Reorient the rotor blades. 63 flipped faces → 0 flipped faces.">](https://liamding.cc/mesh-repair-mcp/gallery/#propeller-winding)<br>**[Reorient the rotor blades](https://liamding.cc/mesh-repair-mcp/gallery/#propeller-winding)**<br>63 flipped faces → 0 flipped faces | [<img src="docs/images/comparisons/plate-hole.png" width="432" alt="Restore the missing bore. 1 bore → 2 bores.">](https://liamding.cc/mesh-repair-mcp/gallery/#plate-hole)<br>**[Restore the missing bore](https://liamding.cc/mesh-repair-mcp/gallery/#plate-hole)**<br>1 bore → 2 bores |
| [<img src="docs/images/comparisons/cap-opening.png" width="432" alt="Seal a missing cap. 24 open edges → 0 open edges.">](https://liamding.cc/mesh-repair-mcp/gallery/#cap-opening)<br>**[Seal a missing cap](https://liamding.cc/mesh-repair-mcp/gallery/#cap-opening)**<br>24 open edges → 0 open edges | [<img src="docs/images/comparisons/bell-reduction.png" width="432" alt="Simplify a turned bell. 1,392 triangles → 200 triangles.">](https://liamding.cc/mesh-repair-mcp/gallery/#bell-reduction)<br>**[Simplify a turned bell](https://liamding.cc/mesh-repair-mcp/gallery/#bell-reduction)**<br>1,392 triangles → 200 triangles |
| <a name="remove-three-loose-fragments-beside-a-mounting-tab"></a>[<img src="docs/images/comparisons/detached-fragments.png" width="432" alt="Remove loose fragments. 4 components → 1 component.">](https://liamding.cc/mesh-repair-mcp/gallery/#detached-fragments)<br>**[Remove loose fragments](https://liamding.cc/mesh-repair-mcp/gallery/#detached-fragments)**<br>4 components → 1 component | [<img src="docs/images/comparisons/rippled-dome.png" width="432" alt="Smooth a rippled canopy. 0.32 peak to peak → 1.35e-05 peak to peak.">](https://liamding.cc/mesh-repair-mcp/gallery/#rippled-dome)<br>**[Smooth a rippled canopy](https://liamding.cc/mesh-repair-mcp/gallery/#rippled-dome)**<br>0.32 peak to peak → 1.35e-05 peak to peak |
| [<img src="docs/images/comparisons/duplicated-fins.png" width="432" alt="Deduplicate heat sink fins. 32 duplicate faces → 0 duplicate faces.">](https://liamding.cc/mesh-repair-mcp/gallery/#duplicated-fins)<br>**[Deduplicate heat sink fins](https://liamding.cc/mesh-repair-mcp/gallery/#duplicated-fins)**<br>32 duplicate faces → 0 duplicate faces | [<img src="docs/images/comparisons/gear-section.png" width="432" alt="Section a gear shell. 480 triangles → 294 triangles.">](https://liamding.cc/mesh-repair-mcp/gallery/#gear-section)<br>**[Section a gear shell](https://liamding.cc/mesh-repair-mcp/gallery/#gear-section)**<br>480 triangles → 294 triangles |
| [<img src="docs/images/comparisons/loose-vertices.png" width="432" alt="Remove loose vertices. 12 unused vertices → 0 unused vertices.">](https://liamding.cc/mesh-repair-mcp/gallery/#loose-vertices)<br>**[Remove loose vertices](https://liamding.cc/mesh-repair-mcp/gallery/#loose-vertices)**<br>12 unused vertices → 0 unused vertices | <a name="restore-a-dented-panel-to-its-reference-surface"></a>[<img src="docs/images/comparisons/dented-panel.png" width="432" alt="Restore a dented panel. 0.42 max depth → 0 max depth.">](https://liamding.cc/mesh-repair-mcp/gallery/#dented-panel)<br>**[Restore a dented panel](https://liamding.cc/mesh-repair-mcp/gallery/#dented-panel)**<br>0.42 max depth → 0 max depth |
| [<img src="docs/images/comparisons/hose-seam.png" width="432" alt="Stitch a hose seam. 2 parts → 1 part.">](https://liamding.cc/mesh-repair-mcp/gallery/#hose-seam)<br>**[Stitch a hose seam](https://liamding.cc/mesh-repair-mcp/gallery/#hose-seam)**<br>2 parts → 1 part | [<img src="docs/images/comparisons/arch-thickness.png" width="432" alt="Give an arch thickness. 42 open edges → 0 open edges.">](https://liamding.cc/mesh-repair-mcp/gallery/#arch-thickness)<br>**[Give an arch thickness](https://liamding.cc/mesh-repair-mcp/gallery/#arch-thickness)**<br>42 open edges → 0 open edges |
| [<img src="docs/images/comparisons/repair-thin-walls.png" width="432" alt="Thicken a thin wall. 0.10 Z thickness → 0.42 Z thickness.">](https://liamding.cc/mesh-repair-mcp/gallery/#repair-thin-walls)<br>**[Thicken a thin wall](https://liamding.cc/mesh-repair-mcp/gallery/#repair-thin-walls)**<br>0.10 Z thickness → 0.42 Z thickness | [<img src="docs/images/comparisons/voxel-joint.png" width="432" alt="Rebuild a shaft joint. 2 shells → 1 shell.">](https://liamding.cc/mesh-repair-mcp/gallery/#voxel-joint)<br>**[Rebuild a shaft joint](https://liamding.cc/mesh-repair-mcp/gallery/#voxel-joint)**<br>2 shells → 1 shell |

[All 32 comparisons with inputs, outputs and recipes](docs/visual-guide.md) · [How to reproduce them](examples/visual_gallery/README.md) · [Run an example](examples/README.md)

</details>

<details>
<summary><b>Textured GLB</b> · Recover a missing strip on the Avocado model</summary>

<a name="recover-a-missing-looking-patch-on-a-textured-avocado"></a>

![Two views of a textured avocado. A strip of the cut surface disappears when back faces are hidden. Correcting the triangle winding restores the strip.](docs/images/repair-gallery/asset-winding.png)

**A winding error on a textured mesh.** We reversed 88 triangles on Microsoft's Avocado model and rendered it with back-face culling. Correcting their winding brought the conflicting edges from 29 to 0. Writing the corrected indices back into this particular GLB reproduced the original file byte for byte. [Reproduce the case and see the model credit](docs/gallery.md#recover-a-missing-looking-patch-on-a-textured-avocado)

</details>

## MCP tools

Full mode exposes **48 tools**. A 49th, `mesh_build_from_code`, runs trusted Blender Python only when explicitly enabled. [Illustrated examples for every tool](docs/tool-examples.md) · [Arguments and permissions](docs/tools.md) · [28 geometry operations](docs/advanced-operations.md)

<details>
<summary>Find an illustrated example by tool name</summary>

| Workflow | Worked examples |
| --- | --- |
| <a name="inspect-a-static-glb"></a>[Static GLB](docs/tool-examples.md#inspect-a-static-glb) | <a id="demo-mesh-glb-audit" name="user-content-demo-mesh-glb-audit"></a>[`mesh_glb_audit`](docs/tool-examples.md#user-content-demo-mesh-glb-audit) |
| <a name="check-a-cad-export"></a>[Auto and CAD](docs/tool-examples.md#check-a-cad-export) | <a id="demo-mesh-auto-repair" name="user-content-demo-mesh-auto-repair"></a>[`mesh_auto_repair`](docs/tool-examples.md#user-content-demo-mesh-auto-repair) · <a id="demo-mesh-check" name="user-content-demo-mesh-check"></a>[`mesh_check`](docs/tool-examples.md#user-content-demo-mesh-check) · <a id="demo-mesh-fix" name="user-content-demo-mesh-fix"></a>[`mesh_fix`](docs/tool-examples.md#user-content-demo-mesh-fix) · <a id="demo-mesh-deliver" name="user-content-demo-mesh-deliver"></a>[`mesh_deliver`](docs/tool-examples.md#user-content-demo-mesh-deliver) |
| <a name="preview-and-approve-an-edit"></a><a name="preview-accept-and-undo-an-edit"></a>[Preview and undo](docs/tool-examples.md#preview-accept-and-undo-an-edit) | <a id="demo-mesh-open" name="user-content-demo-mesh-open"></a>[`mesh_open`](docs/tool-examples.md#user-content-demo-mesh-open) · <a id="demo-mesh-inspect" name="user-content-demo-mesh-inspect"></a>[`mesh_inspect`](docs/tool-examples.md#user-content-demo-mesh-inspect) · <a id="demo-mesh-propose" name="user-content-demo-mesh-propose"></a>[`mesh_propose`](docs/tool-examples.md#user-content-demo-mesh-propose) · <a id="demo-mesh-reject" name="user-content-demo-mesh-reject"></a>[`mesh_reject`](docs/tool-examples.md#user-content-demo-mesh-reject) · <a id="demo-mesh-accept" name="user-content-demo-mesh-accept"></a>[`mesh_accept`](docs/tool-examples.md#user-content-demo-mesh-accept) · <a id="demo-mesh-export" name="user-content-demo-mesh-export"></a>[`mesh_export`](docs/tool-examples.md#user-content-demo-mesh-export) · <a id="demo-mesh-undo" name="user-content-demo-mesh-undo"></a>[`mesh_undo`](docs/tool-examples.md#user-content-demo-mesh-undo) · <a id="demo-mesh-trace" name="user-content-demo-mesh-trace"></a>[`mesh_trace`](docs/tool-examples.md#user-content-demo-mesh-trace) · <a id="demo-blender-open" name="user-content-demo-blender-open"></a>[`blender_open`](docs/tool-examples.md#user-content-demo-blender-open) · <a id="demo-blender-copy" name="user-content-demo-blender-copy"></a>[`blender_copy`](docs/tool-examples.md#user-content-demo-blender-copy) |
| <a name="inspect-and-repair-a-mesh"></a><a name="inspect-a-file-or-repair-a-mesh-in-a-session"></a>[Inspect and edit](docs/tool-examples.md#inspect-a-file-or-repair-a-mesh-in-a-session) | <a id="demo-mesh-file-inspect" name="user-content-demo-mesh-file-inspect"></a>[`mesh_file_inspect`](docs/tool-examples.md#user-content-demo-mesh-file-inspect) · <a id="demo-mesh-capabilities" name="user-content-demo-mesh-capabilities"></a>[`mesh_capabilities`](docs/tool-examples.md#user-content-demo-mesh-capabilities) · <a id="demo-mesh-repair" name="user-content-demo-mesh-repair"></a>[`mesh_repair`](docs/tool-examples.md#user-content-demo-mesh-repair) · <a id="demo-mesh-session-open" name="user-content-demo-mesh-session-open"></a>[`mesh_session_open`](docs/tool-examples.md#user-content-demo-mesh-session-open) · <a id="demo-mesh-session-inspect" name="user-content-demo-mesh-session-inspect"></a>[`mesh_session_inspect`](docs/tool-examples.md#user-content-demo-mesh-session-inspect) · <a id="demo-mesh-elements" name="user-content-demo-mesh-elements"></a>[`mesh_elements`](docs/tool-examples.md#user-content-demo-mesh-elements) · <a id="demo-mesh-apply" name="user-content-demo-mesh-apply"></a>[`mesh_apply`](docs/tool-examples.md#user-content-demo-mesh-apply) · <a id="demo-mesh-apply-batch" name="user-content-demo-mesh-apply-batch"></a>[`mesh_apply_batch`](docs/tool-examples.md#user-content-demo-mesh-apply-batch) · <a id="demo-mesh-explore" name="user-content-demo-mesh-explore"></a>[`mesh_explore`](docs/tool-examples.md#user-content-demo-mesh-explore) |
| <a name="track-versions-and-recover-edits"></a><a name="branch-compare-and-recover-work"></a>[Compare and recover](docs/tool-examples.md#branch-compare-and-recover-work) | <a id="demo-mesh-branch" name="user-content-demo-mesh-branch"></a>[`mesh_branch`](docs/tool-examples.md#user-content-demo-mesh-branch) · <a id="demo-mesh-compare" name="user-content-demo-mesh-compare"></a>[`mesh_compare`](docs/tool-examples.md#user-content-demo-mesh-compare) · <a id="demo-mesh-restore" name="user-content-demo-mesh-restore"></a>[`mesh_restore`](docs/tool-examples.md#user-content-demo-mesh-restore) · <a id="demo-mesh-set-backend" name="user-content-demo-mesh-set-backend"></a>[`mesh_set_backend`](docs/tool-examples.md#user-content-demo-mesh-set-backend) · <a id="demo-mesh-sessions-list" name="user-content-demo-mesh-sessions-list"></a>[`mesh_sessions_list`](docs/tool-examples.md#user-content-demo-mesh-sessions-list) · <a id="demo-mesh-operation-status" name="user-content-demo-mesh-operation-status"></a>[`mesh_operation_status`](docs/tool-examples.md#user-content-demo-mesh-operation-status) |
| <a name="observe-verify-and-deliver"></a><a name="render-verify-and-export-a-candidate"></a>[Verify and export](docs/tool-examples.md#render-verify-and-export-a-candidate) | <a id="demo-mesh-observe" name="user-content-demo-mesh-observe"></a>[`mesh_observe`](docs/tool-examples.md#user-content-demo-mesh-observe) · <a id="demo-mesh-verify" name="user-content-demo-mesh-verify"></a>[`mesh_verify`](docs/tool-examples.md#user-content-demo-mesh-verify) · <a id="demo-mesh-review" name="user-content-demo-mesh-review"></a>[`mesh_review`](docs/tool-examples.md#user-content-demo-mesh-review) · <a id="demo-mesh-finalize" name="user-content-demo-mesh-finalize"></a>[`mesh_finalize`](docs/tool-examples.md#user-content-demo-mesh-finalize) · <a id="demo-mesh-session-export" name="user-content-demo-mesh-session-export"></a>[`mesh_session_export`](docs/tool-examples.md#user-content-demo-mesh-session-export) · <a id="demo-mesh-export-trajectory" name="user-content-demo-mesh-export-trajectory"></a>[`mesh_export_trajectory`](docs/tool-examples.md#user-content-demo-mesh-export-trajectory) · <a id="demo-mesh-benchmark" name="user-content-demo-mesh-benchmark"></a>[`mesh_benchmark`](docs/tool-examples.md#user-content-demo-mesh-benchmark) |
| <a name="work-with-blender-scenes-and-builds"></a><a name="work-with-blender-scenes-attributes-and-builds"></a>[Blender and builds](docs/tool-examples.md#work-with-blender-scenes-attributes-and-builds) | <a id="demo-blender-import-asset" name="user-content-demo-blender-import-asset"></a>[`blender_import_asset`](docs/tool-examples.md#user-content-demo-blender-import-asset) · <a id="demo-blender-scene-info" name="user-content-demo-blender-scene-info"></a>[`blender_scene_info`](docs/tool-examples.md#user-content-demo-blender-scene-info) · <a id="demo-blender-open-object" name="user-content-demo-blender-open-object"></a>[`blender_open_object`](docs/tool-examples.md#user-content-demo-blender-open-object) · <a id="demo-blender-apply-candidate" name="user-content-demo-blender-apply-candidate"></a>[`blender_apply_candidate`](docs/tool-examples.md#user-content-demo-blender-apply-candidate) · <a id="demo-blender-inspect-interactions" name="user-content-demo-blender-inspect-interactions"></a>[`blender_inspect_interactions`](docs/tool-examples.md#user-content-demo-blender-inspect-interactions) · <a id="demo-blender-combine-objects" name="user-content-demo-blender-combine-objects"></a>[`blender_combine_objects`](docs/tool-examples.md#user-content-demo-blender-combine-objects) · <a id="demo-blender-audit-attributes" name="user-content-demo-blender-audit-attributes"></a>[`blender_audit_attributes`](docs/tool-examples.md#user-content-demo-blender-audit-attributes) · <a id="demo-blender-transfer-attributes" name="user-content-demo-blender-transfer-attributes"></a>[`blender_transfer_attributes`](docs/tool-examples.md#user-content-demo-blender-transfer-attributes) · <a id="demo-blender-live-result" name="user-content-demo-blender-live-result"></a>[`blender_live_result`](docs/tool-examples.md#user-content-demo-blender-live-result) · <a id="demo-mesh-build-from-code" name="user-content-demo-mesh-build-from-code"></a>[`mesh_build_from_code`](docs/tool-examples.md#user-content-demo-mesh-build-from-code) · <a id="demo-mesh-builds-list" name="user-content-demo-mesh-builds-list"></a>[`mesh_builds_list`](docs/tool-examples.md#user-content-demo-mesh-builds-list) · <a id="demo-mesh-read-build" name="user-content-demo-mesh-read-build"></a>[`mesh_read_build`](docs/tool-examples.md#user-content-demo-mesh-read-build) |

</details>

## Project guide

[Report a failed check](https://github.com/alphadl/mesh-repair-mcp/issues/new?template=cad-regression.yml) or [request a missing tool](https://github.com/alphadl/mesh-repair-mcp/issues/new?template=missing-tool.yml) with a synthetic example. Keep proprietary geometry and personal paths private.

- [Documentation](docs/README.md) covers the Python API, Blender integration, verification and migration.
- [Contributing](CONTRIBUTING.md) explains how to run the tests and report a reproducible mesh defect.
- The main project uses the [MIT license](LICENSE). Only the [standalone Blender extension](blender/mesh_repair_mcp/) and its ZIP use [GPL-3.0-or-later](blender/mesh_repair_mcp/LICENSE). See [project provenance](PROVENANCE.md) for asset credits.

<a name="community--mentions"></a>
## Ecosystem integrations & community

<details>
<summary>Hosted integrations, community listings and coverage</summary>

[![MCPservers.org](https://img.shields.io/badge/MCPservers.org-374151)](https://mcpservers.org/servers/alphadl/mesh-repair-mcp)
[![Mesh Repair MCP on mcprush](https://mcprush.com/badge/mesh-repair-mcp/compact.svg)](https://mcprush.com/to/mesh-repair-mcp?ref=badge)
[![TensorBlock MCP Index](https://img.shields.io/badge/TensorBlock-MCP_Index-475569)](https://www.tensorblock.co/mcp/servers/github-alphadl-mesh-repair-mcp-e6e7f68f)

| Source | Type | What it covers |
| --- | --- | --- |
| [Vidimus · Mesh Repair & CAD Gate](https://vidimus.run/engines/alphadl/mesh-repair) | Hosted MCP integration | [10 uncached cloud calls on synthetic meshes](https://liamding.cc/mesh-repair-mcp/cases/#vidimus) with v0.11.0. Removing one duplicate triangle left 240 faces. The reloaded plate passed the 30.00 ± 0.05 mm spacing check and failed a 30.50 mm target at the same tolerance. |
| [Glama](https://glama.ai/mcp/servers/alphadl/mesh-repair-mcp#tool-definition-quality) | Tool definition quality | The December 2026 TDQS grade covers the five Core tool definitions. |
| [ComfyUI-Manager](https://github.com/Comfy-Org/ComfyUI-Manager) | Upstream integration | [Merged PR #3797](https://github.com/Comfy-Org/ComfyUI-Manager/pull/3797) added [ComfyUI Mesh Repair](https://github.com/alphadl/ComfyUI-MeshRepair#install) to the custom node catalog. |
| [The American Industrialist](https://www.theamericanindustrialist.com/feed/mesh-repair-mcp-0-3-1-checks-cad-stl-exports-against-drawing) | Tool overview | CAD export checks in the v0.3.1 release. |
| [Saetab](https://saetab.com/en/s/mesh-repair-mcp) | Project summary | STL inspection, repairs on copies and export verification. |
| [Robotics Agent Skills](https://github.com/arpitg1304/robotics-agent-skills/blob/main/skills/isaac-sim/references/assets-and-import.md#check-stl-scale-before-conversion) | Community guide | An optional CLI check catches millimetre-to-metre scale errors on a gripper adapter before Isaac Sim import. |
| [Awesome Blender](https://github.com/agmmnn/awesome-blender) | Community listing | Included in the MCP, Agents & Skills collection. |
| [SolidCraft Plugins](https://tharje.github.io/solidcraft-plugins/plugins/mesh-check-viewer/) | Plugin listing | Community directory entry for Mesh Check Viewer. |
| [TensorBlock Awesome MCP Servers](https://github.com/TensorBlock/awesome-mcp-servers) | Community listing | Mesh Repair MCP is listed in the Multimedia Processing collection. |
| [Awesome CAD Agent](https://github.com/pando-ai-labs/awesome-cad-agent) | Community listing | Included in the Mechanical CAD MCP Servers collection. |

[The textured Avocado example and mirrored-instance winding checks](https://huggingface.co/posts/alphadl/220133064229494) · [Share a result / 分享使用结果](https://github.com/alphadl/mesh-repair-mcp/issues/new?template=integration.yml)

</details>
