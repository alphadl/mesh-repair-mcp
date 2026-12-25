# Mesh Repair MCP

<!-- mcp-name: io.github.alphadl/mesh-repair-mcp -->

[![PyPI v0.8.0](https://img.shields.io/badge/PyPI-v0.8.0-2463A1?logo=pypi&logoColor=white)](https://pypi.org/project/mesh-repair-mcp/0.8.0/)
[![Main branch CI](https://github.com/alphadl/mesh-repair-mcp/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/alphadl/mesh-repair-mcp/actions/workflows/test.yml)
[![Official MCP Registry](https://img.shields.io/badge/MCP-Official%20Registry-16665B)](https://registry.modelcontextprotocol.io/?q=mesh-repair-mcp)
[![GitHub Marketplace](https://img.shields.io/badge/GitHub-Marketplace-2088FF?logo=github&logoColor=white)](https://github.com/marketplace/actions/mesh-repair-mcp-stl-check)
[![Glama TDQS A, 4.3 out of 5 for five tool definitions](https://img.shields.io/badge/Glama_TDQS-A_4.3%2F5-15803D)](https://glama.ai/mcp/servers/alphadl/mesh-repair-mcp#tool-definition-quality)
<br>
[![100 complete GLBs audited](https://img.shields.io/badge/GLB_audit-100_models-087F8C)](https://liamding.cc/mesh-repair-mcp/verification/)
[![58.6 million triangles audited](https://img.shields.io/badge/Triangles_audited-58.6M-087F8C)](benchmarks/generated/study.json)
[![Tested with Blender 4.3.2](https://img.shields.io/badge/Blender-4.3.2_tested-D66B12?logo=blender&logoColor=white)](https://github.com/alphadl/mesh-repair-mcp/actions/workflows/blender-extension.yml)
[![Companion nodes listed in ComfyUI-Manager](https://img.shields.io/badge/ComfyUI--Manager-Listed-6366F1)](https://github.com/Comfy-Org/ComfyUI-Manager/pull/3797)
[![CAD acceptance across 3 clients and 7 cases](https://img.shields.io/badge/CAD-3_clients_%C3%97_7_cases-2563EB)](https://github.com/alphadl/mesh-repair-mcp/actions/workflows/cad-acceptance.yml)

**A verification and repair layer for AI-generated 3D geometry.**

Mesh Repair MCP lets your agent inspect a mesh, repair a copy, and reopen the exported file to verify it against your requirements. Run it locally through MCP (Codex, Claude, Cursor), the CLI, or the Python API.

- **[Check a complete GLB](https://liamding.cc/mesh-repair-mcp/verification/)** — Compare the indexed surface with exact position groups and inspect seam evidence before editing. [中文实测](https://liamding.cc/mesh-repair-mcp/verification/?lang=zh) · [Example report](https://liamding.cc/mesh-repair-mcp/verification/sample-en.html)
- **[Inspect 100 generated GLBs](https://liamding.cc/mesh-repair-mcp/generated/)** — In 52 files, boundary edges disappear when coincident positions share an index. Ten of those also gain non-manifold edges. [See the measurements and six local recovery tests](benchmarks/generated/).
- **[Repair a mesh without losing a feature](https://liamding.cc/mesh-repair-mcp/cases/)** — The repair closes a gap in a hollow collar, reducing open edges from 96 to zero while preserving the central bore.
- **[Catch a design error in a watertight STL](https://liamding.cc/mesh-repair-mcp/spacing.html)** — Both hole centers pass individually, but their spacing measures 40.08 mm against a 40.05 mm limit. Your agent can use the reported 0.03 mm excess to revise the CAD model and check the next export.

[Watch the SolidCraft replay](https://liamding.cc/mesh-repair-mcp/solidcraft/) · [中文交互示例](https://liamding.cc/mesh-repair-mcp/spacing.html?lang=zh) · [Check an STL in CI](#check-an-stl-in-github-actions)

**[Try an STL in your browser](https://liamding.cc/mesh-repair-mcp/playground/)** · [免安装试用](https://liamding.cc/mesh-repair-mcp/playground/?lang=zh) · [Compare six CAD exports](https://liamding.cc/mesh-repair-mcp/integrations/) · [30-case benchmark](https://liamding.cc/mesh-repair-mcp/benchmark/)

**[Set up Auto repair](https://liamding.cc/mesh-repair-mcp/auto/)** · [中文安装与验收](https://liamding.cc/mesh-repair-mcp/auto/?lang=zh) · [Verified export](https://liamding.cc/mesh-repair-mcp/auto/bracket-en.html) · [Blocked export](https://liamding.cc/mesh-repair-mcp/auto/offset-en.html)

## Check a generated GLB

Run this in the folder containing a self-contained static GLB. Open `review/report.html` locally or read `review/report.json` in a pipeline. Use a fresh directory for each run.

```sh
uvx --from mesh-repair-mcp==0.8.0 mesh-repair glb model.glb --out-dir review
```

The default command leaves the source untouched. Full MCP clients can call `mesh_glb_audit`. Add `--lang zh` for Chinese or `--repair` to request a separate, rechecked copy. Cleanup is limited to repeated-index triangles and same-winding duplicates in supported single-primitive assets. The tool never welds UV seams. The report covers triangle and edge checks. Use the [separate intersection verifier](docs/intersections.md) and review appearance in your renderer.

On [100 unmodified GLBs](benchmarks/generated/study.json), 21 passed the scoped checks, 44 needed review, 27 retained defects and 8 yielded independently checked copies. All originals kept their source hashes.

At 20 seconds per file, the [indexed self-intersection search](docs/intersections.md) completed 34/100 searches, up from 0/100 with the scalar search. Timeouts also rose from 16 to 23. A completed search can still be inconclusive. The [12-task delivery evaluation](docs/agent-evaluation.md) separately measures correct edits, preservation and refusals with known answers.

[GLB formats and exit codes](docs/glb.md) · [Search coverage and timeouts](https://liamding.cc/mesh-repair-mcp/verification/#search) · [Agent trials](https://liamding.cc/mesh-repair-mcp/verification/#agents)

## Try it with your agent

[Download the two sample parts](https://liamding.cc/mesh-repair-mcp/auto/sample-parts.zip), unzip them in your project, and ask your assistant to run this check.

> Check bracket.stl against drawing.json. Repair a copy, keep the original, and show me the before-and-after report. If the export fails, tell me which requirement it missed.

[Auto mode](docs/auto.md) removes duplicate faces and corrects face winding, then reopens the saved file. Repeat the check with `offset.stl` to see how a misplaced hole blocks delivery. Without drawing requirements, Auto checks geometry alone.

To try it without an assistant, run this [uv](https://docs.astral.sh/uv/) command in the unzipped sample folder.

```sh
uvx --from mesh-repair-mcp==0.8.0 mesh-repair auto bracket.stl --contract drawing.json
```

Open `bracket-review/report.html` for the before and after views. The folder also contains `report.json` and the verified `repaired.stl`.

[![Six measured mesh comparisons. A hollow collar goes from 96 open edges to zero while keeping its bore. Other cases show winding, smoothing, simplification, debris removal and hole filling.](docs/images/comparisons/repairs.gif)](https://liamding.cc/mesh-repair-mcp/gallery/)

**[Explore 32 pairs in 3D](https://liamding.cc/mesh-repair-mcp/gallery/)** · [Download models, recipes and viewer](https://liamding.cc/mesh-repair-mcp/gallery/mesh-repair-gallery.zip) · [See 16 comparisons](#before-and-after) · [Browse all 48 tools](#mcp-tools)

**[Try the browser demo](https://liamding.cc/mesh-repair-mcp/)** · **[Run in Google Colab](https://colab.research.google.com/github/alphadl/mesh-repair-mcp/blob/main/examples/plate_demo/quickstart.ipynb)** · [Hugging Face Space](https://huggingface.co/spaces/alphadl/mesh-repair-mcp) · [STL dataset](https://huggingface.co/datasets/alphadl/mesh-repair-plates) · [中文指南](docs/cad-zh.md) · [中文安装](https://liamding.cc/mesh-repair-mcp/install/?lang=zh)

**Get started · PyPI 0.8.0** · [Latest GitHub release](https://github.com/alphadl/mesh-repair-mcp/releases/latest) · [Compare the Blender, SolidCraft and ComfyUI examples](examples/README.md#compare-three-workflows)

| Use it in | Get started |
| --- | --- |
| Cursor or VS Code | **[Install in Cursor][cursor-install]** · **[Install in VS Code][vscode-install]** — review the CAD mode command in your editor. |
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

[cursor-install]: https://cursor.com/install-mcp?name=mesh-repair-mcp&config=eyJjb21tYW5kIjoidXZ4IiwiYXJncyI6WyJtZXNoLXJlcGFpci1tY3BAMC44LjAiLCItLWNhZCIsIi0td29ya3NwYWNlIiwifi8ubWVzaC1yZXBhaXItd29ya3NwYWNlIl19
[vscode-install]: https://vscode.dev/redirect/mcp/install?name=mesh-repair-mcp&config=%7B%22type%22%3A%22stdio%22%2C%22command%22%3A%22uvx%22%2C%22args%22%3A%5B%22mesh-repair-mcp%400.8.0%22%2C%22--cad%22%2C%22--workspace%22%2C%22~%2F.mesh-repair-workspace%22%5D%7D

Codex, Claude Code, Cursor and VS Code need [uv](https://docs.astral.sh/uv/getting-started/installation/) on your PATH. If an app link is blocked, [copy the settings](https://liamding.cc/mesh-repair-mcp/install/). For guided checks, choose the [Codex or Claude Code plugin](docs/plugins.md) instead.

**[Explore mesh repair cases](https://liamding.cc/mesh-repair-mcp/cases/)** · [中文案例](https://liamding.cc/mesh-repair-mcp/cases/?lang=zh) · [Share your result / 分享使用结果](https://github.com/alphadl/mesh-repair-mcp/issues/new?template=integration.yml)

Using Blender, a 3D printing slicer or Hunyuan3D? Tell us what you wanted to preserve and what happened. A short description is enough. Keep private files and paths out of public issues.

## Catch a wrong hole and regenerate the part

This command starts with the right hole 0.5 mm too far out. It checks the STL, corrects the CAD parameter once and checks a fresh export against the same drawing. No input file or external CAD engine is required.

```sh
uvx --from mesh-repair-mcp==0.8.0 mesh-repair plate-loop --requirements '60 x 40 x 6 mm mounting plate, two 5 mm through holes, centers (-20,0) and (20,0) mm, spacing 40 mm, tolerance ±0.05 mm.' --right-x 20.5 --out trial
```

Open the two reports linked from `trial/trace.json`. The measured spacing changes from **40.50 mm (blocked)** to **40.00 mm (accepted)**. The [English and Chinese planning guide](https://github.com/alphadl/mesh-repair-mcp/blob/main/docs/intent.md) explains how to keep the drawing fixed. Automatic regeneration is limited to this two-bore plate recipe. For other parts, use your own CAD source and check each export.

## Try the plate

**Would your CAD agent catch a hole 0.5 mm out of place?** All four sample plates are watertight. Only one matches the drawing.

![Illustrated CAD workflow. A plate has 40.50 mm hole spacing. Correcting the source parameter removes a 0.50 mm offset and the next STL check measures 40.00 mm.](docs/images/cad-plate.gif)

[15-second video](https://liamding.cc/mesh-repair-mcp/mesh-repair-cad.mp4) · [Offline demo and STLs](https://liamding.cc/mesh-repair-mcp/two-hole-plate-demo.zip) · [中文演示](https://liamding.cc/mesh-repair-mcp/?lang=zh) · [Client setup](docs/clients.md) · [SolidCraft](examples/solidcraft/) · [build123d and OpenSCAD](examples/integrations/README.md) · [Repair gallery](#before-and-after) · [Tool reference](docs/tools.md)

The browser demo and Hugging Face Space show recorded results. Switch from **Offset by 0.5 mm** to **As drawn** to see why the verdict changes. To run the actual checker without installing anything locally, open the [Colab notebook](https://colab.research.google.com/github/alphadl/mesh-repair-mcp/blob/main/examples/plate_demo/quickstart.ipynb) and choose **Runtime → Run all**. It generates the four plates in the cloud. No file upload is needed. You can also [build the demo offline](examples/plate_demo/README.md).

To run the same checks on your machine, use [uv](https://docs.astral.sh/uv/) and a fresh output directory.

```sh
uvx --from mesh-repair-mcp mesh-repair cad-demo --out plate-demo
```

The demo generates four local STLs and checks them against the same drawing. Expect one `ready` and three `failed` verdicts. Open `plate-demo/report.json` for the measurements. The illustration shows a source edit. The checker leaves CAD files unchanged.

| Export | What the checker finds |
| --- | --- |
| Nominal plate | Two Ø5 mm bores, 40 mm apart |
| Missing hole | One through-hole instead of two |
| Shifted hole | 40.5 mm spacing, 0.5 mm over target |
| Undersized hole | Ø4 mm on the right, 1 mm below target |

For your own file, install once in a Python 3.10+ environment. No Blender or API key is required for STL.

```sh
python -m pip install mesh-repair-mcp
mesh-repair doctor
mesh-repair check part.stl --json
```

For the demo drawing, run `mesh-repair check plate-demo/nominal.stl --contract plate-demo/plate.json --json`. For another part, change the requirements to match the drawing. The first bore check covers straight circular through-holes along Z on a single flat plate. Unsupported measurements can require review. [Limits and CI exit codes](docs/cad.md)

## Check an STL in GitHub Actions

After checkout and CAD export on a Linux runner with Python 3.10+ and `venv`, add this step. Use [plate.json](examples/cad/plate.json) as a starting point and set the dimensions and tolerances from your own drawing.

```yaml
- name: Verify the exported plate
  id: plate
  uses: alphadl/mesh-repair-mcp@7620798a3ed78d74d71de15c9b4157a974fff0fa
  with:
    stl: out/plate.stl
    contract: cad/plate.json
```

Pin the action to a reviewed commit SHA for production. The pinned action above installs Mesh Repair MCP 0.8.0 in a temporary environment, prints the JSON verdict and fails on `failed`, `needs_review` or an error. Omit `contract` for basic solid checks without drawing dimensions. [Check limits and exit codes](docs/cad.md)

Open the job summary to see drawing targets, measured values and deviations. The action uploads HTML and JSON reports for seven days even when verification blocks delivery. Set `upload: 'false'` for local reports only. To include recoverable model geometry in an interactive offline view, opt in with `preview: 'true'`. [Report examples and outputs](docs/action.md)

The [pinned action](https://github.com/alphadl/mesh-repair-mcp/blob/7620798a3ed78d74d71de15c9b4157a974fff0fa/action.yml) supports the multi-level straight walls in the [default SolidCraft exports](examples/solidcraft/#compare-two-tessellations).

Have an export that passes geometry checks but misses a drawing requirement? [Share a minimal case](https://github.com/alphadl/mesh-repair-mcp/issues/new?template=cad-regression.yml) with a synthetic model, the expected value and the measurement. Remove private geometry and local paths.

## Give an agent four CAD tools

Choose one [client setup](docs/clients.md) per project to avoid duplicate tools. For project-specific paths, use the [project installer](docs/clients.md#install-for-one-project).

Look for `mesh_check`, `mesh_fix`, `mesh_compare` and `mesh_deliver` in a new session. Try this prompt in the directory containing the demo.

> Resolve plate-demo/offset.stl and plate-demo/plate.json in this project to absolute paths. Read the JSON and pass it as acceptance to mesh_check with the absolute STL path. Report the actual spacing and identify which CAD parameter should change. Leave the file untouched.

For full editing, GLB or scene workflows, use the [complete MCP setup](#connect-an-mcp-client). The base CLI also previews plain triangle OBJ files. Advanced OBJ, PLY and GLB import use the optional `assets` extra.

## Run your first repair

With Python 3.10 or newer, install the published package and run the included demo. The geometry check uses NumPy and runs without Blender.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install mesh-repair-mcp
mesh-repair demo --out-dir first-repair
```

On Windows PowerShell, use `py -m venv .venv` and `.\.venv\Scripts\Activate.ps1` for the environment steps.

Open `first-repair/candidate.obj`. The tetrahedron looks much the same, but a duplicate triangle and an unused vertex are gone, and its four faces now point outward. In `first-repair/report.json`, non-manifold edges drop from **3 to 0**. The verdict is `needs_review` because this workflow leaves self-intersection unchecked. [Annotated before and after](docs/images/first-repair.svg)

To try your own STL or geometry-only triangle OBJ, give the run a fresh output directory. The input file stays in place.

```sh
mesh-repair run part.stl --out-dir part-review --save-candidate
```

**Need a checked STL for CAD?** Open a `solid` session with `mesh_session_open`, set your expected dimensions and tolerances in `acceptance`, then use `mesh_session_export` with a new `.stl` path. The server reloads the staged file and checks the actual rounded geometry before publishing it. [Read the STL checks and limits](docs/delivery.md#stl-import-and-export)

<a name="connect-a-blender-or-mesh-agent"></a>

## Connect an MCP client

Choose one mode for each client and project. All four modes are included in the same package.

| Task | Mode | Tools | Project setup |
| --- | --- | ---: | --- |
| Check a file or request a conservative repair with a report | **Auto** | 2 | `mesh-repair setup codex --mode auto` |
| Inspect, stage, compare and deliver a CAD candidate separately | **CAD** | 4 | `mesh-repair setup codex --mode cad` |
| Use Auto reports and staged CAD delivery in one agent session | **Core** | 5 | `mesh-repair setup codex --mode core` |
| Edit preview sessions, advanced assets or Blender scenes | **Full** | 48 | `mesh-repair setup codex --mode full` |

Replace `codex` with `claude`, `cursor` or `vscode`. A new plain `mcp-config` selects Auto; bare stdio and existing workspace configs retain their full catalog. Code execution remains a separate explicit option. [Client setup and Core](docs/clients.md#five-tools-in-one-project)

Already connected? Preview `mesh-repair setup codex --upgrade --mode core --dry-run`, then omit `--dry-run` to probe the new server, back up recognized settings and upgrade. Hand-edited entries are preserved for manual review. [Upgrade and rollback](docs/clients.md#upgrade-a-project-or-change-its-mode)

In the original six-task trial, two agents each completed the synthetic tasks with nine calls. That trial's five-tool catalog took 3,456 tokens compared with 11,062 for the full catalog. These historical counts cover tool definitions only; rerun the scorer for the current definitions. [Tasks, scoring and limits](benchmarks/tool_selection/README.md)

The [recovery suite](benchmarks/tool_selection/README.md) also exercises rejected calls and recovery over a real persistent MCP connection. The [asset regression corpus](benchmarks/asset_regression/README.md) separates licensed external geometry, injected defects and synthetic intent pairs. These bounded suites do not estimate success on arbitrary user models.

Run this in the same environment as the demo. It prints the server command, arguments and absolute workspace path. For clients that use `mcpServers` JSON, copy the entry into your existing settings. For a client with a stdio setup form, enter the printed command and arguments there.

```sh
mesh-repair mcp-config --workspace first-repair/workspace
```

Reconnect your client and substitute the `session_id` from `first-repair/report.json` in this request.

> Inspect session `<session_id>`. Which defect counts changed? What still needs checking?

For a saved Blender scene, include the path to your Blender executable.

```sh
mesh-repair mcp-config --full --workspace mesh-work --blender /absolute/path/to/blender
```

If your client uses a setup form, copy the printed Blender environment setting as well. To repair one opening, select the object, inspect its boundary loops, patch the intended loop on a branch and compare with the original. The walkthrough includes the permissions and arguments for each call. [Cap one opening](docs/tools.md#cap-one-opening) · [Runnable MCP example](examples/repair_triangular_hole.py)

<a name="reproducible-cases"></a>

## Before and after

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

<details>
<summary><b>Textured GLB</b> · Recover a missing strip on the Avocado model</summary>

<a name="recover-a-missing-looking-patch-on-a-textured-avocado"></a>

![Two views of a textured avocado. A strip of the cut surface disappears when back faces are hidden. Correcting the triangle winding restores the strip.](docs/images/repair-gallery/asset-winding.png)

**A winding error on a textured mesh.** We reversed 88 triangles on Microsoft's Avocado model and rendered it with back-face culling. Correcting their winding brought the conflicting edges from 29 to 0. Writing the corrected indices back into this particular GLB reproduced the original file byte for byte. [Reproduce the case and see the model credit](docs/gallery.md#recover-a-missing-looking-patch-on-a-textured-avocado)

</details>

## Repair coverage

For a geometry-only STL or triangle OBJ with duplicate faces, unused vertices or inconsistent winding, start with the CLI demo workflow. For a cap, seam, boolean or local surface edit, use a Blender session and select the affected region. For textured assets, start from the scene object so you can inspect its materials, UV seams and the repaired copy together. [Operation guide](docs/advanced-operations.md) · [Blender attribute guide](docs/attribute-audit.md)

A closed mesh can still have the wrong shape. Set the checks you know, such as a target component count or [expected genus](docs/delivery.md#check-the-surface-topology). For supported plates, [declare the hole dimensions](docs/cad.md#express-the-design-requirements) in the contract. Check the coverage of each measurement before exporting. The Blender benchmark recorded the expected behavior on all 17 synthetic fixtures. Its actual geometry verdicts were **14 `needs_review` and 3 `failed`**. The [100-GLB audit](benchmarks/generated/) separates full-file inspection and verified index cleanup from earlier controlled patch recovery. The source files have no ground truth for general repair success. [Fixture definitions](examples/advanced/benchmark_cases.json) · [Evaluate your own assets](docs/asset-evaluation.md)

## Project guide

[Report a failed check](https://github.com/alphadl/mesh-repair-mcp/issues/new?template=cad-regression.yml) or [request a missing tool](https://github.com/alphadl/mesh-repair-mcp/issues/new?template=missing-tool.yml) with a synthetic example. Keep proprietary geometry and personal paths private.

- [Documentation](docs/README.md) covers the Python API, Blender integration, verification and migration.
- [Contributing](CONTRIBUTING.md) explains how to run the tests and report a reproducible mesh defect.
- The main project uses the [MIT license](LICENSE). Only the [standalone Blender extension](blender/mesh_repair_mcp/) and its ZIP use [GPL-3.0-or-later](blender/mesh_repair_mcp/LICENSE). See [project provenance](PROVENANCE.md) for asset credits.

<a name="community--mentions"></a>
## Ecosystem integrations & community

[![MCPservers.org](https://img.shields.io/badge/MCPservers.org-374151)](https://mcpservers.org/servers/alphadl/mesh-repair-mcp)
[![Mesh Repair MCP on mcprush](https://mcprush.com/badge/mesh-repair-mcp/compact.svg)](https://mcprush.com/to/mesh-repair-mcp?ref=badge)
[![TensorBlock MCP Index](https://img.shields.io/badge/TensorBlock-MCP_Index-475569)](https://www.tensorblock.co/mcp/servers/github-alphadl-mesh-repair-mcp-e6e7f68f)

| Source | Type | What it covers |
| --- | --- | --- |
| [Glama](https://glama.ai/mcp/servers/alphadl/mesh-repair-mcp#tool-definition-quality) | Tool definition quality | The December 2026 TDQS grade covers the five Core tool definitions. |
| [ComfyUI-Manager](https://github.com/Comfy-Org/ComfyUI-Manager) | Upstream integration | [Merged PR #3797](https://github.com/Comfy-Org/ComfyUI-Manager/pull/3797) added [ComfyUI Mesh Repair](https://github.com/alphadl/ComfyUI-MeshRepair#install) to the custom node catalog. |
| [The American Industrialist](https://www.theamericanindustrialist.com/feed/mesh-repair-mcp-0-3-1-checks-cad-stl-exports-against-drawing) | Tool overview | CAD export checks in the v0.3.1 release. |
| [Saetab](https://saetab.com/en/s/mesh-repair-mcp) | Project summary | STL inspection, repairs on copies and export verification. |
| [Awesome Blender](https://github.com/agmmnn/awesome-blender) | Community listing | Included in the MCP, Agents & Skills collection. |
| [SolidCraft Plugins](https://tharje.github.io/solidcraft-plugins/plugins/mesh-check-viewer/) | Plugin listing | Community directory entry for Mesh Check Viewer. |
| [TensorBlock Awesome MCP Servers](https://github.com/TensorBlock/awesome-mcp-servers) | Community listing | Mesh Repair MCP is listed in the Multimedia Processing collection. |
| [Awesome CAD Agent](https://github.com/pando-ai-labs/awesome-cad-agent) | Community listing | Included in the Mechanical CAD MCP Servers collection. |

Author post & discussion: [the Avocado example and mirrored-instance winding checks on Hugging Face](https://huggingface.co/posts/alphadl/220133064229494).

## MCP tools

The full server exposes **48 tools**. A 49th, `mesh_build_from_code`, runs trusted Blender Python when explicitly enabled. Expand any tool for an illustrated example and its before and after values. These diagrams explain the call. For measured model pairs and runnable recipes, see the [3D gallery guide](docs/visual-guide.md).

Use `mesh-repair tools --list` to find a tool in the terminal, or `mesh-repair tools` for the full JSON schemas. A tool can accept several geometry operations. For example, `mesh_apply` can run `fill_patch` on Blender. The advanced backends register 28 distinct operations in total. [Tool arguments](docs/tools.md) · [Geometry operations by backend](docs/advanced-operations.md)

[Preview an edit](#preview-accept-and-undo-an-edit) · [Repair a mesh](#inspect-a-file-or-repair-a-mesh-in-a-session) · [Compare versions](#branch-compare-and-recover-work) · [Verify and export](#render-verify-and-export-a-candidate) · [Blender scenes](#work-with-blender-scenes-attributes-and-builds)

### Inspect a static GLB

<details>
<summary><code>mesh_glb_audit</code> · Compare two views of the same GLB before welding</summary>

![An elephant mesh has 115,504 boundary edges. Grouping exact positions removes the apparent boundary and reveals 648 edges shared by more than two faces.](docs/images/tool-examples/mesh_glb_audit.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_glb_audit`<a id="demo-mesh-glb-audit" name="user-content-demo-mesh-glb-audit"></a> | In the [TRELLIS.2 elephant](benchmarks/generated/results.json#L5), 115,504 edges have a single incident face. | Grouping exact positions leaves no boundary edges but exposes 648 edges with more than two faces. Review these regions in the [offline report](docs/glb.md) before considering any weld. |

</details>

### Check a CAD export

<details>
<summary><code>mesh_auto_repair</code> · Repair a copy, reopen it and write an offline report</summary>

![A five-face mesh with a repeated triangle becomes four faces. The copy is verified and the source stays intact.](docs/images/tool-examples/mesh_auto_repair.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_auto_repair`<a id="demo-mesh-auto-repair" name="user-content-demo-mesh-auto-repair"></a> | The [test OBJ](examples/meshes/inverted-tetrahedron.obj) has 5 triangles, an unused vertex and inward winding. | The reopened copy has 4 outward triangles. The HTML report distinguishes geometry checks from drawing requirements. |

</details>

<details open>
<summary><code>mesh_check</code> · Check the distance between two holes</summary>

![DRAWING 40.00 mm Required spacing → EXPORTED STL 40.50 mm 0.50 mm over target · check fails](docs/images/tool-examples/mesh_check.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_check`<a id="demo-mesh-check" name="user-content-demo-mesh-check"></a> | A closed plate requires 40 mm spacing. | The exported STL measures 40.5 mm. The hole check fails and the file is unchanged. |

[Related 3D example · Correct the hole spacing](https://liamding.cc/mesh-repair-mcp/gallery/#plate-spacing)

</details>

<details>
<summary><code>mesh_fix</code> · Try a repair on a separate branch</summary>

![ORIGINAL SOLID Reversed face Winding conflict Keep the original session → CLEANUP AND ORIENTATION Original ID Candidate ID Compare both sessions](docs/images/tool-examples/mesh_fix.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_fix`<a id="demo-mesh-fix" name="user-content-demo-mesh-fix"></a> | A solid has a reversed face. | A cleanup and orientation attempt creates a candidate branch with its own verdict. Keep both IDs for `mesh_compare`. |

[Related 3D example · Reorient the rotor blades](https://liamding.cc/mesh-repair-mcp/gallery/#propeller-winding)

</details>

<details>
<summary><code>mesh_deliver</code> · Write and recheck an approved STL</summary>

![READY CANDIDATE Reviewed Version selected Choose a fresh STL path → SAVED OUTPUT STL Read back Decoded fingerprint Check the stored geometry](docs/images/tool-examples/mesh_deliver.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_deliver`<a id="demo-mesh-deliver" name="user-content-demo-mesh-deliver"></a> | A corrected candidate has a ready verdict. | Export the reviewed version to a fresh STL path and read the decoded fingerprint. |

</details>

<a name="preview-and-approve-an-edit"></a>

### Preview, accept and undo an edit

The mesh examples use the [duplicate-face fixture](examples/meshes/inverted-tetrahedron.obj). The Blender example uses a saved part with UVs and two materials. [Reproduce the fixtures](examples/cases.py)

<details>
<summary><code>mesh_open</code> · Start a session from an OBJ</summary>

![LOCAL MESH OBJ 5 vertices 5 triangles Read the original geometry → NEW SESSION r0 Baseline Session ID issued Inspect before editing](docs/images/tool-examples/mesh_open.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_open`<a id="demo-mesh-open" name="user-content-demo-mesh-open"></a> | A local OBJ contains 5 vertices and 5 triangles. | The returned session ID opens the baseline at revision 0. |

[Related 3D example · Preview a cleanup](https://liamding.cc/mesh-repair-mcp/gallery/#preview-clean)

</details>

<details>
<summary><code>mesh_inspect</code> · Find a repeated face and non-manifold edges</summary>

![CLOSED SILHOUETTE Tetrahedron → INDEXED TOPOLOGY 1 duplicate 3 non-manifold edges Hatching marks the repeated face](docs/images/tool-examples/mesh_inspect.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_inspect`<a id="demo-mesh-inspect" name="user-content-demo-mesh-inspect"></a> | The mesh looks like a closed tetrahedron. | The report identifies 1 duplicate triangle and 3 non-manifold edges. |

[Related 3D example · Preview a cleanup](https://liamding.cc/mesh-repair-mcp/gallery/#preview-clean)

</details>

<details>
<summary><code>mesh_propose</code> · Preview a cleanup without committing it</summary>

![COMMITTED · REVISION 0 5 vertices · 5 triangles → CLEANUP PREVIEW 4 vertices · 4 triangles](docs/images/tool-examples/mesh_propose.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_propose`<a id="demo-mesh-propose" name="user-content-demo-mesh-propose"></a> | The committed mesh has 5 triangles. Preview `clean`. | The candidate has 4 vertices and 4 triangles. Revision 0 still has all 5 triangles. [See the edit](docs/images/first-repair.svg) |

[Related 3D example · Preview a cleanup](https://liamding.cc/mesh-repair-mcp/gallery/#preview-clean)

</details>

<details>
<summary><code>mesh_reject</code> · Discard a pending change</summary>

![PENDING CLEANUP Baseline Preview No change committed → PREVIEW DISCARDED r0 Baseline Same fingerprint Original 5 triangles retained](docs/images/tool-examples/mesh_reject.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_reject`<a id="demo-mesh-reject" name="user-content-demo-mesh-reject"></a> | A cleanup proposal is pending. | The rejection is recorded. Revision 0 retains its original geometry fingerprint. |

[Related 3D example · Preview a cleanup](https://liamding.cc/mesh-repair-mcp/gallery/#preview-clean)

</details>

<details>
<summary><code>mesh_accept</code> · Commit a reviewed candidate</summary>

![FRESH PROPOSAL r0 Pending Clean up the mesh 5 committed triangles → ACCEPTED r1 4 triangles 0 duplicates Review still required](docs/images/tool-examples/mesh_accept.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_accept`<a id="demo-mesh-accept" name="user-content-demo-mesh-accept"></a> | A fresh cleanup proposal is pending on revision 0. | Revision 1 contains 4 triangles and 0 duplicates. |

[Related 3D example · Preview a cleanup](https://liamding.cc/mesh-repair-mcp/gallery/#preview-clean)

</details>

<details>
<summary><code>mesh_export</code> · Check the saved copy against the accepted revision</summary>

![APPROVED REVIEW COPY r1 Workspace 4 triangles Save to a new path → REOPENED OBJ OBJ Match Same fingerprint Review copy of revision 1](docs/images/tool-examples/mesh_export.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_export`<a id="demo-mesh-export" name="user-content-demo-mesh-export"></a> | The accepted revision is in the workspace. Approve a review copy. | Reopening the new OBJ yields the same geometry fingerprint as revision 1. |

[Related 3D example · Preview a cleanup](https://liamding.cc/mesh-repair-mcp/gallery/#preview-clean)

</details>

<details>
<summary><code>mesh_undo</code> · Recover the original triangles</summary>

![CLEANED · REVISION 1 4 triangles → RESTORED · REVISION 2 5 triangles · original fingerprint](docs/images/tool-examples/mesh_undo.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_undo`<a id="demo-mesh-undo" name="user-content-demo-mesh-undo"></a> | Revision 1 contains the cleaned mesh. | Revision 2 restores all 5 original triangles and their original fingerprint. |

[Related 3D example · Preview a cleanup](https://liamding.cc/mesh-repair-mcp/gallery/#preview-clean)

</details>

<details>
<summary><code>mesh_trace</code> · Read the edit history from another client</summary>

![ANOTHER CLIENT r2 Reconnected After undo Read the session history → RECORDED DECISIONS 1 Open 2 Propose 3 Reject 4 Propose 5 Accept 6 Undo 6 events in order](docs/images/tool-examples/mesh_trace.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_trace`<a id="demo-mesh-trace" name="user-content-demo-mesh-trace"></a> | A second client opens the session after undo. | The history shows `open → propose → reject → propose → accept → undo`. |

[Related 3D example · Preview a cleanup](https://liamding.cc/mesh-repair-mcp/gallery/#preview-clean)

</details>

<details>
<summary><code>blender_open</code> · Select a mesh from a saved scene</summary>

![SAVED SCENE .blend Inspection part Selected object Read the named mesh → PREVIEW · REVISION 0 1 inward-facing shell](docs/images/tool-examples/blender_open.svg)

| Tool | Before | After |
| --- | --- | --- |
| `blender_open`<a id="demo-blender-open" name="user-content-demo-blender-open"></a> | A saved scene contains a mesh named `Inspection part`. | The selected object has a preview session at revision 0. Inspection finds 1 inward-facing shell. |

</details>

<details>
<summary><code>blender_copy</code> · Keep the original and add an edited copy</summary>

![ORIGINAL OBJECT 1 inward-facing shell → NEW BLENDER SCENE Original + corrected copy · UV kept](docs/images/tool-examples/blender_copy.svg)

| Tool | Before | After |
| --- | --- | --- |
| `blender_copy`<a id="demo-blender-copy" name="user-content-demo-blender-copy"></a> | The original part faces inward. Its reviewed candidate faces outward. | The new .blend contains both objects, with 1 and 0 inward-facing shells respectively. The copy keeps the UV layer and both material slots. |

</details>

<a name="inspect-and-repair-a-mesh"></a>

### Inspect a file or repair a mesh in a session

The one-shot examples use a mesh with a duplicate face. The session examples follow a three-sided tetrahedral shell through branching, patching and review.

<details>
<summary><code>mesh_file_inspect</code> · Inspect the triangle array on disk</summary>

![NUMPY TRIANGLE INDICES 0 1 2 0 3 1 0 2 3 1 3 2 0 1 2 5 rows · 1 repeated triangle → FILE REPORT 1 duplicate 3 non-manifold edges No input changes](docs/images/tool-examples/mesh_file_inspect.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_file_inspect`<a id="demo-mesh-file-inspect" name="user-content-demo-mesh-file-inspect"></a> | A NumPy input has 5 triangle rows, including one repeated row. | The file report identifies 1 duplicate face and 3 non-manifold edges. |

</details>

<details>
<summary><code>mesh_capabilities</code> · List available edits for a backend</summary>

![SELECTED BACKEND NumPy Which edits can run? Request operation schemas → AVAILABLE OPERATIONS clean orient remove_loose_geometry 3 parameter definitions](docs/images/tool-examples/mesh_capabilities.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_capabilities`<a id="demo-mesh-capabilities" name="user-content-demo-mesh-capabilities"></a> | An agent needs to know which edits NumPy can run. | The catalog gives parameter definitions for its three edits, `clean`, `orient` and `remove_loose_geometry`. |

</details>

<details>
<summary><code>mesh_repair</code> · Run cleanup in one call</summary>

![INPUT FILE 5 faces · 1 duplicate → CLEANUP OUTPUT 4 faces · 0 duplicates · needs_review](docs/images/tool-examples/mesh_repair.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_repair`<a id="demo-mesh-repair" name="user-content-demo-mesh-repair"></a> | A geometry file has 5 faces including a duplicate. Request cleanup. | The output file contains 4 faces and 0 duplicates. Its status is `needs_review`. |

[Related 3D example · Deduplicate heat sink fins](https://liamding.cc/mesh-repair-mcp/gallery/#duplicated-fins)

</details>

<details>
<summary><code>mesh_session_open</code> · Open a shell with a missing face</summary>

![LOCAL NPZ NPZ 3 faces One triangle missing Open the tetrahedral shell → BASELINE · REVISION 0 3 boundary edges](docs/images/tool-examples/mesh_session_open.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_session_open`<a id="demo-mesh-session-open" name="user-content-demo-mesh-session-open"></a> | An NPZ file holds a tetrahedron with one face missing. | A new session starts at revision 0 with 3 faces and 3 open boundary edges. |

</details>

<details>
<summary><code>mesh_session_inspect</code> · Check the current revision and policy</summary>

![PARENT SESSION Revision 0 3 open edges Check the remaining budget → AVAILABLE EDITS 8 attempts left No operation consumed](docs/images/tool-examples/mesh_session_inspect.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_session_inspect`<a id="demo-mesh-session-inspect" name="user-content-demo-mesh-session-inspect"></a> | The agent has the parent session ID and needs an edit budget. | The report shows revision 0, 3 open boundary edges and 8 attempts remaining. |

</details>

<details>
<summary><code>mesh_elements</code> · Find the indices around an opening</summary>

![BOUNDARY QUERY One triangular opening → VERTEX INDICES 0 2 3 Ordered loop \[0, 2, 3\]](docs/images/tool-examples/mesh_elements.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_elements`<a id="demo-mesh-elements" name="user-content-demo-mesh-elements"></a> | The opening is visible, but the agent needs its vertex indices. | The boundary query returns one complete loop, ordered `[0, 2, 3]` for this fixture. |

</details>

<details>
<summary><code>mesh_apply</code> · Patch a selected hole</summary>

![OPEN SHELL 3 faces · 3 open edges → FILL HOLES 4 faces · 0 open edges](docs/images/tool-examples/mesh_apply.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_apply`<a id="demo-mesh-apply" name="user-content-demo-mesh-apply"></a> | The Blender branch has 3 faces and 3 open edges. Run `fill_holes`. | The candidate has 4 faces and 0 open edges. [Run the MCP example](examples/repair_triangular_hole.py) |

[Related 3D example · Patch an octagonal rim](https://liamding.cc/mesh-repair-mcp/gallery/#fill-patch) · [All 28 operations](docs/visual-guide.md)

</details>

<details>
<summary><code>mesh_apply_batch</code> · Apply two edits in one revision</summary>

![REVISION 4 Restored shell 3 open edges Batch two edits → REVISION 5 1 Fill holes 2 Orient 3 Commit 1 revision · 0 open edges](docs/images/tool-examples/mesh_apply_batch.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_apply_batch`<a id="demo-mesh-apply-batch" name="user-content-demo-mesh-apply-batch"></a> | The restored shell is open at revision 4. Submit `fill_holes` and `orient` together. | Both edits commit in one revision (4 → 5). The open-edge count drops from 3 to 0. [See another batch on a hollow collar](#reconnect-a-hollow-collar) |

[Related 3D example · Reconnect a hollow collar](https://liamding.cc/mesh-repair-mcp/gallery/#missing-collar)

</details>

<details>
<summary><code>mesh_explore</code> · Stop a repair plan for review</summary>

![PATCHED SHELL Planner Two decisions Evaluate the candidate → RECORDED RUN 1 Verify 2 Review Stopped at request_review](docs/images/tool-examples/mesh_explore.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_explore`<a id="demo-mesh-explore" name="user-content-demo-mesh-explore"></a> | The shell has been patched. Give the planner two decisions, `verify` and `request_review`. | The recorded run stops after 2 iterations with reason `request_review`. |

</details>

<a name="track-versions-and-recover-edits"></a>

### Branch, compare and recover work

<details>
<summary><code>mesh_branch</code> · Keep the parent intact while testing changes</summary>

![ONLY PARENT Revision 0 Open shell Preserve this state → FORKED SESSIONS Parent · r0 Child · r0 Same mesh · shared budget](docs/images/tool-examples/mesh_branch.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_branch`<a id="demo-mesh-branch" name="user-content-demo-mesh-branch"></a> | Only the parent holds the open shell at revision 0. | A child starts at revision 0 with the same geometry and a shared action budget. The parent remains available. |

</details>

<details>
<summary><code>mesh_compare</code> · Compare a branch with its parent</summary>

![PARENT INSPECTION 3 open edges → PATCHED BRANCH 0 open edges · ranked higher](docs/images/tool-examples/mesh_compare.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_compare`<a id="demo-mesh-compare" name="user-content-demo-mesh-compare"></a> | The parent and the patched branch each have their own inspection. | One comparison shows 3 open edges on the parent and 0 on the branch. Its geometric ranking favors the branch. |

</details>

<details>
<summary><code>mesh_restore</code> · Return to an earlier revision</summary>

![CHILD · REVISION 2 Closed Select revision 0 Return to the earlier opening → CHILD · REVISION 3 Open again History retained Revision 2 is still recorded](docs/images/tool-examples/mesh_restore.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_restore`<a id="demo-mesh-restore" name="user-content-demo-mesh-restore"></a> | The child is closed at revision 2. Select its open revision 0. | Revision 3 restores the opening. The history retains the intervening repair. |

</details>

<details>
<summary><code>mesh_set_backend</code> · Move the branch to Blender</summary>

![NUMPY r0 Child session Existing edit budget Switch the geometry backend → BLENDER r1 Reinspected Budget carried over Same session](docs/images/tool-examples/mesh_set_backend.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_set_backend`<a id="demo-mesh-set-backend" name="user-content-demo-mesh-set-backend"></a> | The child uses NumPy at revision 0. Select Blender. | Blender reinspects the mesh at revision 1. The shared edit budget carries over. |

</details>

<details>
<summary><code>mesh_sessions_list</code> · Find saved sessions from another client</summary>

![RECONNECTED CLIENT ID Workspace Read session records Find the fork → SESSION LINEAGE Parent Child 2 entries · revisions included](docs/images/tool-examples/mesh_sessions_list.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_sessions_list`<a id="demo-mesh-sessions-list" name="user-content-demo-mesh-sessions-list"></a> | A new client connects to the workspace after the fork. | Two entries identify the parent and child, their relationship and their current revisions. |

</details>

<details>
<summary><code>mesh_operation_status</code> · Look up an operation by ID</summary>

![NEW OPERATION ID ? Unknown No stored response Submit the keyed edit → SAME OPERATION ID r2 Completed Response recovered No duplicate edit](docs/images/tool-examples/mesh_operation_status.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_operation_status`<a id="demo-mesh-operation-status" name="user-content-demo-mesh-operation-status"></a> | Lookup of a fresh operation ID returns `unknown`. Submit a keyed edit. | Looking up the same ID now returns `completed` and the stored revision-2 response. [Recovery example](docs/operation-recovery.md) |

</details>

<a name="observe-verify-and-deliver"></a>

### Render, verify and export a candidate

<details>
<summary><code>mesh_observe</code> · See the open edges disappear in a real render</summary>

![BEFORE PATCHING 3 highlighted polygons → MATCHED CAMERA 0 highlighted polygons](docs/images/tool-examples/mesh_observe.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_observe`<a id="demo-mesh-observe" name="user-content-demo-mesh-observe"></a> | The open shell has 3 boundary edges. A three-quarter view highlights 3 polygons.<br>[<img src="docs/images/tool-examples/open-shell-overlay.png" width="135" alt="Open shell with three polygons highlighted">](docs/images/tool-examples/open-shell-overlay.png) | After patching, the same camera and overlay highlight 0 polygons.<br>[<img src="docs/images/tool-examples/patched-shell-overlay.png" width="135" alt="Patched shell with no highlighted polygons">](docs/images/tool-examples/patched-shell-overlay.png) |

[Render the open and patched shell from the same camera](examples/repair_triangular_hole.py)

</details>

<details>
<summary><code>mesh_verify</code> · Check that a through-bore survived</summary>

![INNER RIMS CAPPED Closed · genus 0 · fails → BOTH WALLS BRIDGED Closed · genus 1 · passes](docs/images/tool-examples/mesh_verify.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_verify`<a id="demo-mesh-verify" name="user-content-demo-mesh-verify"></a> | A closed collar must retain one through-bore. Set `options: {"require_closed": true, "expected_components": 1, "expected_genus": 1}`. | Bridging both walls gives genus 1. Capping the inner rims separately gives genus 0 and fails the genus check despite having no open edges. |

[Related 3D example · Reconnect a hollow collar](https://liamding.cc/mesh-repair-mcp/gallery/#missing-collar)

</details>

<details>
<summary><code>mesh_review</code> · Record a reviewer’s decision</summary>

![REVISION 2 r2 Pending No reviewer judgment Await a human decision → DECISION ATTACHED Approved Reviewer note saved Geometry verdict unchanged](docs/images/tool-examples/mesh_review.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_review`<a id="demo-mesh-review" name="user-content-demo-mesh-review"></a> | Revision 2 has no recorded reviewer judgment. Submit approval with a note. | The decision is attached to revision 2. The geometry verdict keeps its previous value. |

</details>

<details>
<summary><code>mesh_finalize</code> · Check the result against a fixed task</summary>

![REQUIREMENTS Closed shell 1 component Check the patched branch → DELIVERY EVIDENCE Geometry passes Shape sampled Review required Final verdict · needs_review](docs/images/tool-examples/mesh_finalize.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_finalize`<a id="demo-mesh-finalize" name="user-content-demo-mesh-finalize"></a> | The fixed task requires a closed shell with 1 component. Finalize the patched branch. | Geometric verification passes. The delivery evidence still says `needs_review` because shape preservation was sampled. [How to read the verdict](docs/delivery.md) |

</details>

<details>
<summary><code>mesh_session_export</code> · Export a candidate and reopen the NPZ</summary>

![REVISION 2 4 faces Review export allowed Write a new file → REOPENED NPZ NPZ Match Same fingerprint Export scope · candidate_only](docs/images/tool-examples/mesh_session_export.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_session_export`<a id="demo-mesh-session-export" name="user-content-demo-mesh-session-export"></a> | The 4-face candidate is at revision 2. Approve a review export. | The new NPZ reopens with the same fingerprint. The export is marked `candidate_only`. |

</details>

<details>
<summary><code>mesh_export_trajectory</code> · Bundle the edit history and evidence</summary>

![WORKSPACE HISTORY Parent Branch 2 sessions · 10 events → PORTABLE ARCHIVE ZIP 2 snapshots Observation PNG Includes edits and lineage](docs/images/tool-examples/mesh_export_trajectory.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_export_trajectory`<a id="demo-mesh-export-trajectory" name="user-content-demo-mesh-export-trajectory"></a> | The parent, branch, edits and observation exist inside the workspace. | The ZIP contains 2 sessions, 10 events, 2 geometry snapshots and the observation PNG. |

</details>

<details>
<summary><code>mesh_benchmark</code> · Separate fixture behavior from the geometry verdict</summary>

![NUMPY FIXTURE healthy_tetra → EXPECTED BEHAVIOR 1/1 Case passed Valid geometry kept Mesh verdict · needs_review](docs/images/tool-examples/mesh_benchmark.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_benchmark`<a id="demo-mesh-benchmark" name="user-content-demo-mesh-benchmark"></a> | Run the `healthy_tetra` fixture on NumPy to check that valid geometry is preserved. | The fixture meets its expected behavior (1/1). The geometry verdict is `needs_review`. |

</details>

<a name="work-with-blender-scenes-and-builds"></a>

### Work with Blender scenes, attributes and builds

These examples use a small test assembly, a pair of objects for attribute transfer and a temporary live bridge. The extra material comparison was rendered with Blender 5.3.1.

<details>
<summary><code>blender_import_asset</code> · Bring a repaired OBJ into Blender</summary>

![STANDALONE OBJ Repaired hollow collar → NEW BLENDER SCENE .blend 1 mesh 576 polygons Bore preserved](docs/images/tool-examples/blender_import_asset.svg)

| Tool | Before | After |
| --- | --- | --- |
| `blender_import_asset`<a id="demo-blender-import-asset" name="user-content-demo-blender-import-asset"></a> | The repaired hollow collar is a stand-alone OBJ. | A new .blend contains one mesh with 576 polygons. [Inspect the source OBJ](examples/meshes/repair-gallery/missing-collar/after.obj) |

[Related 3D example · Reconnect a hollow collar](https://liamding.cc/mesh-repair-mcp/gallery/#missing-collar)

</details>

<details>
<summary><code>blender_scene_info</code> · List the meshes in an assembly</summary>

![ASSEMBLY .blend Inspect saved objects → 5 MESH OBJECTS Includes ClosedCube and Cutter](docs/images/tool-examples/blender_scene_info.svg)

| Tool | Before | After |
| --- | --- | --- |
| `blender_scene_info`<a id="demo-blender-scene-info" name="user-content-demo-blender-scene-info"></a> | An assembly file is available, but the agent needs to identify its objects. | The report lists 5 mesh objects, including `ClosedCube` and `Cutter`. |

</details>

<details>
<summary><code>blender_open_object</code> · Start a session from one scene object</summary>

![CLOSEDCUBE 6 quad faces → ADVANCED SESSION · REVISION 0 8 vertices · 12 triangles](docs/images/tool-examples/blender_open_object.svg)

| Tool | Before | After |
| --- | --- | --- |
| `blender_open_object`<a id="demo-blender-open-object" name="user-content-demo-blender-open-object"></a> | In the assembly, select `ClosedCube`, a Blender mesh with 6 quad faces. | Its advanced session starts at revision 0 with 8 vertices and 12 triangles. |

</details>

<details>
<summary><code>blender_apply_candidate</code> · Write an edited copy into a scene</summary>

![ORIGINAL SCENE 5 mesh objects → NEW SCENE · 6 MESH OBJECTS ClosedCube_Repaired added](docs/images/tool-examples/blender_apply_candidate.svg)

| Tool | Before | After |
| --- | --- | --- |
| `blender_apply_candidate`<a id="demo-blender-apply-candidate" name="user-content-demo-blender-apply-candidate"></a> | The assembly has 5 mesh objects. Write back a reviewed cube snapshot. | The new scene has 6 mesh objects, including both `ClosedCube` and `ClosedCube_Repaired`. |

</details>

<details>
<summary><code>blender_inspect_interactions</code> · Locate possible overlaps</summary>

![TWO OBJECTS · SECTION Possible overlap → CANDIDATES FOR INSPECTION 1 object pair 15 triangle pairs Intersections remain unverified](docs/images/tool-examples/blender_inspect_interactions.svg)

| Tool | Before | After |
| --- | --- | --- |
| `blender_inspect_interactions`<a id="demo-blender-inspect-interactions" name="user-content-demo-blender-inspect-interactions"></a> | Two cube objects appear to overlap. Check the selected pair. | The report flags 1 object pair and 15 candidate triangle pairs for inspection. The intersections remain unverified. |

[Related 3D example · Cut a corner from a solid](https://liamding.cc/mesh-repair-mcp/gallery/#notched-cube)

</details>

<details>
<summary><code>blender_combine_objects</code> · Cut a notch with a Boolean difference</summary>

![OPERANDS · SECTION ClosedCube minus Cutter → BOOLEAN DIFFERENCE · SECTION Notched · 9 polygons](docs/images/tool-examples/blender_combine_objects.svg)

| Tool | Before | After |
| --- | --- | --- |
| `blender_combine_objects`<a id="demo-blender-combine-objects" name="user-content-demo-blender-combine-objects"></a> | Select the overlapping cubes as operands for a geometry-only boolean difference. | A new scene contains the cut mesh `Notched` with 9 polygons, alongside the original objects. |

[Related 3D example · Cut a corner from a solid](https://liamding.cc/mesh-repair-mcp/gallery/#notched-cube)

</details>

<details>
<summary><code>blender_audit_attributes</code> · Check UV seams and material slots</summary>

![ATTRIBUTESOURCE Inspect UVs and materials → SOURCEUV · CHART INVENTORY 6 charts · 12 UV seams · 2 slots](docs/images/tool-examples/blender_audit_attributes.svg)

| Tool | Before | After |
| --- | --- | --- |
| `blender_audit_attributes`<a id="demo-blender-audit-attributes" name="user-content-demo-blender-audit-attributes"></a> | Check the UV and material layout of `AttributeSource`. | The audit counts 6 UV charts on `SourceUV`, 12 UV-discontinuous manifold edges and 2 material slots. |

</details>

<details>
<summary><code>blender_transfer_attributes</code> · Transfer UVs and materials onto a copy</summary>

![RETOPOLOGY TARGET 0 UV layers · 0 material slots → COPY · 96 CORNERS MAPPED SourceUV · 2 slots · review needed](docs/images/tool-examples/blender_transfer_attributes.svg)

| Tool | Before | After |
| --- | --- | --- |
| `blender_transfer_attributes`<a id="demo-blender-transfer-attributes" name="user-content-demo-blender-transfer-attributes"></a> | The target has 0 UV layers and 0 material slots. Transfer them from the source. | The copy gains `SourceUV` and 2 material slots. All 96 corners map, the geometry is preserved and the result requests review. [Attribute guide](docs/attribute-audit.md) |

![The same cube before and after transfer. The right copy has copper and teal checks.](docs/images/tool-examples/transfer-scene.png)

[Reproduce this render](examples/visual_gallery/scene_cases.py) · All 96 face corners mapped. The geometry stayed fixed. The result still needs review.

</details>

<details>
<summary><code>blender_live_result</code> · Recover a scene query by its request ID</summary>

![LIVE BRIDGE ID Request ID Scene query submitted Look up the response → RECOVERED RESULT Original 5-object scene](docs/images/tool-examples/blender_live_result.svg)

| Tool | Before | After |
| --- | --- | --- |
| `blender_live_result`<a id="demo-blender-live-result" name="user-content-demo-blender-live-result"></a> | The client has the request ID of a scene query submitted to a live bridge. | Looking up that ID recovers the original five-object scene result. |

</details>

<details>
<summary><code>mesh_build_from_code</code> · Build a scene from trusted Python</summary>

![EXPLICIT OPT-IN PY Blender Python Trusted code only Code execution enabled → COMPLETED BUILD 5 meshes · build ID and source hash](docs/images/tool-examples/mesh_build_from_code.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_build_from_code` (opt-in)<a id="demo-mesh-build-from-code" name="user-content-demo-mesh-build-from-code"></a> | Enable `--allow-code-execution` and submit a trusted script that creates an assembly. | The build completes with a five-mesh .blend, a build ID and a source-code hash. |

</details>

<details>
<summary><code>mesh_builds_list</code> · Find a completed build</summary>

![NEW WORKSPACE ID 0 builds Empty build history Run the assembly build → SAVED HISTORY .blend 1 build Completed · ID listed Ready for lookup](docs/images/tool-examples/mesh_builds_list.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_builds_list`<a id="demo-mesh-builds-list" name="user-content-demo-mesh-builds-list"></a> | A fresh workspace lists 0 builds. Run the assembly build. | Listing again shows 1 completed build and its ID. |

</details>

<details>
<summary><code>mesh_read_build</code> · Retrieve the submitted source</summary>

![KNOWN BUILD ID Build ID Look up saved source Read the script → RETURNED PYTHON PY 1,886 characters Exact source match No code execution](docs/images/tool-examples/mesh_read_build.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_read_build`<a id="demo-mesh-read-build" name="user-content-demo-mesh-read-build"></a> | Retrieve the script for a known assembly build ID. | The returned source matches all 1,886 characters of the submitted script. |

</details>
