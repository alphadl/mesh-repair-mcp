<img align="right" src="docs/mesh-mark.svg" width="60" height="60" alt="">

# Mesh Repair MCP

<!-- mcp-name: io.github.alphadl/mesh-repair-mcp -->

[![PyPI v0.14.2](https://img.shields.io/badge/PyPI-v0.14.2-2463A1?logo=pypi&logoColor=white)](https://pypi.org/project/mesh-repair-mcp/0.14.2/)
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

**Check a 3D model, repair a copy and verify the saved file.** Mesh Repair MCP runs locally. Keep the original and see exactly what changed in an offline report.

[**Try an STL in your browser**](https://liamding.cc/mesh-repair-mcp/playground/) · [**Compare two AI-generated cats**](https://liamding.cc/mesh-repair-mcp/generated-glb/) · [**Connect an agent**](#connect-an-mcp-client) · [中文](https://liamding.cc/mesh-repair-mcp/?lang=zh)

[![Six measured mesh comparisons. A hollow collar goes from 96 open edges to zero while keeping its bore. Other cases show winding, smoothing, simplification, debris removal and hole filling.](docs/images/comparisons/repairs.gif)](https://liamding.cc/mesh-repair-mcp/gallery/)

*The collar gets 96 missing triangles back from an approved reference. Its center bore stays open.* [Rotate 32 pairs](https://liamding.cc/mesh-repair-mcp/gallery/) · [View a share card](https://liamding.cc/mesh-repair-mcp/share/)

**AI generates. We verify.** The collar has zero boundary edges after repair. Its [recorded result](https://liamding.cc/mesh-repair-mcp/gallery/cases/missing-collar/recipe.json) still says `needs_review` because self-intersections were not checked. [Rotate the mesh and inspect the patch](https://liamding.cc/mesh-repair-mcp/#collar-demo).

| Start with | First step | What to look for |
| --- | --- | --- |
| Your own model | [STL, OBJ or NPZ](#repair-your-own-model) · [Static GLB](#check-a-generated-glb) | Which copy passed and what still needs review |
| A CAD drawing | [Four watertight plates](#try-the-plate) · [GitHub Actions](#check-an-stl-in-github-actions) | Only one plate matches the hole dimensions |
| A creative tool | [ComfyUI workflow](https://github.com/alphadl/ComfyUI-MeshRepair#repair-a-textured-glb) · [Blender](blender/README.md) | Compare the geometry and the textured view |
| A program or agent | [Python](docs/api.md) · [CLI](docs/auto.md) · [MCP](#connect-an-mcp-client) · [Agent skill](#one-skill) | Read the saved verdict before forwarding a file |

**New in 0.14.2** · [Share cards](docs/share.md) now distinguish the original GLB from the requested pair. [Report an unexpected result](https://github.com/alphadl/mesh-repair-mcp/issues/new?template=mesh-report.yml) · [Pick a first issue](https://github.com/alphadl/mesh-repair-mcp/contribute)

<a name="repair-your-own-model-in-011"></a>

## Repair your own model

Start with a local STL, plain triangle OBJ or geometry NPZ. Auto keeps the original and writes an offline report. By default it cleans up duplicate or degenerate faces and corrects winding. Open edges stay open.

```sh
uvx --from mesh-repair-mcp==0.14.2 mesh-repair auto part.stl
```

Open `part-review/report.html`. Use a fresh directory for another run with `--out-dir`. Add `--inspect-only` to skip repair or `--lang zh` for Chinese. [Install uv](https://docs.astral.sh/uv/) or use `python -m pip install mesh-repair-mcp` with Python 3.10+.

### Read the evidence

Inspect the input, repair a copy, compare the changes and reopen the export. Use the verdict for the requested operation. For a new output, check its path and export verification before delivery.

For a shared [Asset Verification Report v0.1](https://liamding.cc/verify/report/v0.1/#mesh-pair), download the optional [converter](https://liamding.cc/verify/report/v0.1/convert.py) and run `python convert.py mesh report.json` on a Mesh Auto report. For paired GLB exports, keep the geometry and render roles separate. The converter reads the saved report locally and leaves the original unchanged.

| Auto result | What to do |
| --- | --- |
| `ready` (exit 0) | A new copy needs `export_verified=true` and a populated output path. If no copy was needed, keep the original. |
| `needs_review` (3) | Inspect the marked areas and incomplete checks. Keep review files out of the next job. |
| `failed` (1) | Check which requirement failed, correct the source and rerun. |
| Error (2) | Check the input, dependencies and output folder. A report may not exist. |

Geometry checks alone do not establish appearance, printability or design intent. [Check against a drawing](docs/cad.md) · [Restore missing faces from a reference](docs/auto.md#restore-known-missing-faces) · [Inspect face changes](docs/face-changes.md)

## Check a generated GLB

Try a textured mesh on CPU with no model download, GPU or API key. Use new directory names on repeat runs.

```sh
uvx --from mesh-repair-mcp==0.14.2 mesh-repair glb-demo --out glb-demo
uvx --from mesh-repair-mcp==0.14.2 mesh-repair auto glb-demo/seam.glb --geometry-copy --out-dir pair
```

Open `pair/report.html`. The input still needs review. The geometry copy goes from four boundary edges to zero. **Use `geometry.glb` for the closed surface and `render.glb` for textures.** Review the appearance separately.

For your own static GLB, replace `glb-demo/seam.glb` with the file path. The exact seam check keeps positions fixed. To allow small position changes near crossings, use the [optional solver](docs/glb.md#repair-local-crossings).

```sh
uvx --from 'mesh-repair-mcp[untangle]==0.14.2' mesh-repair auto glb-demo/crossing.glb --untangle --out-dir checked
```

In **Auto** use `status`, `export_verified` and both top-level paths for a pair. Here `delivery_status` describes the input. In a **standalone GLB audit**, use `geometry_copy.status` for the geometry copy or `delivery_status` for a strict check without a pair. [Decision guide](docs/compatibility.md) · [Four real cases](docs/generated-glb-workflows.md)

## One skill

[Install uv](https://docs.astral.sh/uv/) and use a compatible Agent Skills client with Node.js:

```sh
npx skills add alphadl/mesh-repair-mcp --skill mesh-repair
```

Try `/mesh-repair part.stl` in Claude Code or `$mesh-repair part.stl` in Codex. The same runner handles plain triangle OBJ, geometry NPZ and static GLB. No MCP configuration is needed. [Manual install, privacy and CLI](docs/share.md) · [Existing MCP clients](#connect-an-mcp-client)

The **skill** adds a local `share/` folder to the normal Auto report. Open `share/index.html` to save a PNG or GIF and copy the Markdown summary. Paths and source filenames stay out of the card. Use `--metrics-only` to hide the shape. Review before sharing. The full report stays private.

## Try it with your agent

Install once with Python 3.10+ in your project environment. Pick the GLB profile for a single tool, `mesh_glb_audit`.

```sh
python -m pip install mesh-repair-mcp
mesh-repair setup codex --mode glb
```

> Clean the indices of model.glb on a copy for review. Preserve the textures and seams, then show what changed and which risks remain.

For a closed-solid requirement, request strict verification instead. The server rejects simultaneous `review` and `strict` requests.

**CAD setup** · [Install in Cursor][cursor-install] · [Install in VS Code][vscode-install] · [Other clients](https://liamding.cc/mesh-repair-mcp/install/) · [中文安装](https://liamding.cc/mesh-repair-mcp/install/?lang=zh)

[cursor-install]: https://cursor.com/install-mcp?name=mesh-repair-mcp&config=eyJjb21tYW5kIjoidXZ4IiwiYXJncyI6WyJtZXNoLXJlcGFpci1tY3BAMC4xNC4yIiwiLS1jYWQiLCItLXdvcmtzcGFjZSIsIn4vLm1lc2gtcmVwYWlyLXdvcmtzcGFjZSJdfQ%3D%3D
[vscode-install]: https://vscode.dev/redirect/mcp/install?name=mesh-repair-mcp&config=%7B%22type%22%3A%22stdio%22%2C%22command%22%3A%22uvx%22%2C%22args%22%3A%5B%22mesh-repair-mcp%400.14.2%22%2C%22--cad%22%2C%22--workspace%22%2C%22~%2F.mesh-repair-workspace%22%5D%7D

<a name="connect-a-blender-or-mesh-agent"></a>

## Connect an MCP client

Choose one mode per project. Replace `codex` with `claude`, `cursor` or `vscode` as needed. [Setup and upgrades](docs/clients.md#upgrade-a-project-or-change-its-mode)

| Task | Mode | Tools | Project setup |
| --- | --- | ---: | --- |
| Inspect a static GLB or request a checked copy | **GLB** | 1 | `mesh-repair setup codex --mode glb` |
| Check STL, geometry NPZ, plain triangle OBJ or static GLB and request a report | **Auto** | 2 | `mesh-repair setup codex --mode auto` |
| Inspect, stage, compare and deliver a CAD candidate | **CAD** | 4 | `mesh-repair setup codex --mode cad` |
| Use Auto reports and staged CAD delivery in one agent session | **Core** | 5 | `mesh-repair setup codex --mode core` |
| Edit preview sessions, advanced assets or Blender scenes | **Full** | 48 | `mesh-repair setup codex --mode full` |

Use GLB or Full for `mesh_glb_audit`. For `mesh_auto_repair` on a static GLB, choose Auto, Core or Full. [Tool reference](docs/tools.md) · [Illustrated examples](docs/tool-examples.md)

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
uvx --from mesh-repair-mcp==0.14.2 mesh-repair cad-demo --out plate-demo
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
uvx --from mesh-repair-mcp==0.14.2 mesh-repair auto bracket.stl --contract drawing.json
```

Open `bracket-review/report.html`. Compare the [verified bracket](https://liamding.cc/mesh-repair-mcp/auto/bracket-en.html) with the [blocked export](https://liamding.cc/mesh-repair-mcp/auto/offset-en.html). Without a drawing this workflow checks geometry alone.

## Check an STL in GitHub Actions

After checkout and CAD export on a Linux runner with Python 3.10+ and `venv`, add this step. Use [plate.json](examples/cad/plate.json) as a starting point and set the dimensions and tolerances from your own drawing.

```yaml
- name: Verify the exported plate
  id: plate
  uses: alphadl/mesh-repair-mcp@f28f25610b8e66e0bc8b4fe1914f4c462f779926
  with:
    stl: out/plate.stl
    contract: cad/plate.json
```

Pin the action to a reviewed commit SHA for production. The pinned action above installs Mesh Repair MCP 0.14.2 in a temporary environment, prints the JSON verdict and fails on `failed`, `needs_review` or an error. Omit `contract` for basic solid checks without drawing dimensions. [Check limits and exit codes](docs/cad.md)

Open the job summary to see drawing targets, measured values and deviations. The action uploads HTML and JSON reports for seven days even when verification blocks delivery. Set `upload: 'false'` for local reports only. To include recoverable model geometry in an interactive offline view, opt in with `preview: 'true'`. [Report examples and outputs](docs/action.md)

The [pinned action](https://github.com/alphadl/mesh-repair-mcp/blob/f28f25610b8e66e0bc8b4fe1914f4c462f779926/action.yml) supports the multi-level straight walls in the [default SolidCraft exports](examples/solidcraft/#compare-two-tessellations).

## Repair coverage

[1,000 GLBs from 20 generators](https://liamding.cc/mesh-repair-mcp/glb-1000/) · In the **0.14.1** replay, 377 files passed geometry and render checks. Of these, 96 were already closed, 244 needed exact seam reconstruction and 37 passed after local crossing repair. This measures workflow coverage on the sample. [Recount the results](benchmarks/glb1000/) · [Why the owl stayed in review](https://liamding.cc/mesh-repair-mcp/glb-1000/#file-044)

<details>
<summary>Earlier studies, agent comparisons and limitations</summary>

- **[Texture and geometry replay](benchmarks/generated/README.md#seam-reconstruction-in-013)**. The 25 closed copies kept all 2,020,648 triangles at the same coordinates. All 38 render copies, including 13 with image declaration corrections alone, matched the original pixels in [seven Blender views per model](benchmarks/generated/README.md#additional-views-and-independent-geometry-checks). Four inputs were already thin sheets. Check the intended shape separately. [Per-file evidence](benchmarks/generated/geometry-0.13.0.json)
- **[100 unmodified GLBs](benchmarks/generated/study.json)**. In 52 files, grouping identical coordinates removed all boundary edges. Ten of those also gained non-manifold edges. The scoped audit yielded 21 passes, 44 reviews, 27 unresolved defects and 8 checked copies. Source hashes stayed unchanged. These files lack ground truth for general repair success.
- **[Intersection search](docs/intersections.md)**. At 20 seconds per file, the indexed search completed 34/100 searches, up from 0/100 with the scalar search. Timeouts rose from 16 to 23. A completed search may still be inconclusive.
- **[0.10.0 strict replay](https://liamding.cc/mesh-repair-mcp/verification/#strict)**. On 33 byte-identical review copies, **6** cleared the separate strict geometry checks, **16** still needed review and **11** failed. Of the 8 reaching intersection testing, 2 remained unresolved at the chosen tolerance. Earlier checks stopped the other 25. All 264 removed faces were traced back to source triangles. [Scope and reproduction](docs/intersections.md#strict-replay-on-identical-glb-copies-in-010).
- **[0.9.0 review copies](https://liamding.cc/mesh-repair-mcp/verification/#review)**. On the same 41 files, scripted `review=true` verified **33/33** targeted cleanups and left all **8/8** controls unchanged. The older conservative request produced **8/33**. All **25** additional copies retained warnings. [Separate strict checks](https://liamding.cc/mesh-repair-mcp/verification/strict-0.9.0.json) returned 22 `needs_review`, 11 `failed` and zero `ready`. [Protocol and separate 16-attempt pilot](docs/agent-evaluation.md#review-copies-in-090).
- **[41 original GLBs, 82 independent attempts](https://liamding.cc/mesh-repair-mcp/verification/#whole-agents)**. Both arms passed **33/33** targeted index cleanups and preserved **8/8** controls. Agents with Full MCP access made **zero tool calls** and edited the files in Python. A separate scripted run of the GLB tool returned **8/33** verified review copies under its narrower write policy. [Protocol](docs/agent-evaluation.md#paired-cleanup-of-whole-glbs) · [Per-file results](benchmarks/agent_delivery/whole-agents.json)
- **[When agents chose MCP repairs](https://liamding.cc/mesh-repair-mcp/verification/#adoption)**. In a Full client that showed the new startup guide, verified deliveries matching MCP outputs went from **0/4 to 4/4** (three STLs and one GLB). Both sides scored **12/12**. Calls rose from 4 to 28. Revising tool descriptions and check results alone left matches at 0/4. These small comparisons reuse one sample. [Methods and limits](docs/agent-evaluation.md#choosing-a-repair-tool) · [Task records](benchmarks/agent_delivery/repair-adoption.json)
- **[Python vs Python + MCP](https://liamding.cc/mesh-repair-mcp/verification/#paired)**. Both scored **12/12** in one paired trial with 24 fresh Codex contexts. The MCP arm submitted 33.8% fewer Python characters but ran more snippets (61 vs 48). It used 17 STL checks and two GLB audits. [Methods and limits](docs/agent-evaluation.md) · [Per-task data](benchmarks/agent_delivery/paired-0.8.1.json)
- **[Blender fixtures](examples/advanced/benchmark_cases.json)**. All 17 matched expected behavior. Actual geometry verdicts were 14 `needs_review` and 3 `failed`. [Evaluate your own assets](docs/asset-evaluation.md) · [Inspect UVs and materials](docs/attribute-audit.md)

</details>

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

[Find a task](https://github.com/alphadl/mesh-repair-mcp/issues?q=is%3Aissue+is%3Aopen+label%3A%22help+wanted%22) · [Run one regression test](CONTRIBUTING.md) · [Share a workflow](https://github.com/alphadl/mesh-repair-mcp/issues/new?template=integration.yml) · [Version compatibility](docs/compatibility.md)

A minimal counterexample is welcome. In [#20](https://github.com/alphadl/mesh-repair-mcp/issues/20), two cubes touching at one corner showed how a defect can hide behind a lower total. The test now checks each affected location. For an unexpected result, review the optional diagnostic summary in the local report before you [open an issue](https://github.com/alphadl/mesh-repair-mcp/issues/new?template=mesh-report.yml). Keep customer files, paths and full reports local.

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

## Related projects

[**AlphaDL Verify**](https://liamding.cc/verify/) · [2D and 3D benchmarks](https://liamding.cc/verify/benchmarks/#glb-study) · [Report schema v0.1](https://liamding.cc/verify/report/v0.1/schema.json)

**Working with a 2D drawing?** [SVG Verify MCP](https://github.com/alphadl/svg-verify-mcp) tests an edit on a copy, flags changes outside the selected region and checks that the saved object can still be edited. [Try the SVG demo](https://liamding.cc/svg-verify-mcp/) · [Installation](https://github.com/alphadl/svg-verify-mcp#install)
