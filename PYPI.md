# Mesh Repair MCP

<!-- mcp-name: io.github.alphadl/mesh-repair-mcp -->

**Verify a 3D model locally, repair a copy and reopen it before delivery.** Try a sample with Python 3.10+ and NumPy. No model upload, API key or Blender installation is needed.

[Try an STL](https://liamding.cc/mesh-repair-mcp/playground/) · [Compare two textured GLBs](https://liamding.cc/mesh-repair-mcp/generated-glb/) · [Connect an agent](https://liamding.cc/mesh-repair-mcp/auto/) · [中文](https://liamding.cc/mesh-repair-mcp/?lang=zh)

```sh
python -m pip install mesh-repair-mcp==0.14.2
mesh-repair glb-demo --out example
mesh-repair auto example/seam.glb --geometry-copy --out-dir pair
```

Open `pair/report.html`. In this example, the original still needs review and the pair passes. Use `geometry.glb` for closed geometry and `render.glb` to check appearance. Use fresh directories to repeat the demo. [Understand the verdicts](https://github.com/alphadl/mesh-repair-mcp/blob/main/docs/compatibility.md) · [Contribute a small test](https://github.com/alphadl/mesh-repair-mcp/contribute)

**New in 0.14.2** · Use the optional diagnostic summary in offline reports to [report a problem](https://github.com/alphadl/mesh-repair-mcp/issues/new?template=mesh-report.yml). Review all counts before sharing. The updated [share card runner](https://github.com/alphadl/mesh-repair-mcp/blob/main/docs/share.md) distinguishes the original and its verified copies.

**Optional GLB solver** · [Repair self-intersections on a textured GLB](https://liamding.cc/mesh-repair-mcp/untangle/). The optional local solver moves vertices near crossings, preserves render indices, UVs, materials and image bytes, and checks the exported surface again. Of 12 previously blocked 3D Arena models, 11 passed the shape limits. One stayed in review after its crossings cleared. [Replay the measured cases](https://github.com/alphadl/mesh-repair-mcp/blob/main/benchmarks/generated/untangle.md)

**Reference checks** · Use `mesh-repair auto damaged.stl --reference approved.stl --inspect-only` to compare a file with an approved export. Replace `--inspect-only` with `--restore-missing` only to recover known missing faces on existing vertices. The saved copy must match the full oriented reference and pass all declared checks. [Try the files](https://liamding.cc/mesh-repair-mcp/#repair) · [Read the report](https://liamding.cc/mesh-repair-mcp/auto/collar-en.html) · [Reopen in Blender](https://github.com/alphadl/mesh-repair-mcp/blob/main/docs/blender-user-asset.md)

Run `mesh-repair doctor --json` to check your [installed readers and optional backends](https://github.com/alphadl/mesh-repair-mcp/blob/main/docs/dependencies.md). Auto accepts plain triangle OBJ in the base installation. Install `mesh-repair-mcp[assets]` for general OBJ, PLY, GLB and glTF geometry in Python sessions. The optional `[native]` extra installs MeshLib only. That backend also needs separately supplied pymeshutils. NumPy now reports bounded triangle intersections. Check [face IDs and displacements](https://github.com/alphadl/mesh-repair-mcp/blob/main/docs/face-changes.md) in the repair report.

**Inspect a static GLB locally.** Run `mesh-repair glb model.glb --out-dir review` to compare indexed edges, exact position groups and UV seam evidence. Open `review/report.html` or read `report.json`. Add `--review` to remove exact zero-area faces and repeated oriented index triples on a review copy. The report lists remaining risks. This mode supports embedded WebP textures on eligible assets and never marks a copy ready for delivery. The conservative `--repair` option withholds copies with unresolved geometry flags. Use `--strict` for vertex links and self-intersections, or `mesh-repair auto model.glb` for strict cleanup. For a standalone strict GLB check, read `delivery_status`. For Auto, read `status` and `export_verified`. Review appearance separately. Run `mesh-repair glb-demo --out glb-demo` for a textured example. Install one MCP tool with `mesh-repair setup codex --mode glb`. [100 whole GLBs and 12 delivery tasks](https://liamding.cc/mesh-repair-mcp/verification/) · [中文报告](https://liamding.cc/mesh-repair-mcp/verification/?lang=zh)

**[Try an STL in your browser](https://liamding.cc/mesh-repair-mcp/playground/)** · [免安装试用](https://liamding.cc/mesh-repair-mcp/playground/?lang=zh) · [Compare six CAD exports](https://liamding.cc/mesh-repair-mcp/integrations/) · [30-case benchmark](https://liamding.cc/mesh-repair-mcp/benchmark/)

**[Set up Auto repair](https://liamding.cc/mesh-repair-mcp/auto/)** · [中文安装与验收](https://liamding.cc/mesh-repair-mcp/auto/?lang=zh) · [Verified export](https://liamding.cc/mesh-repair-mcp/auto/bracket-en.html) · [Blocked export](https://liamding.cc/mesh-repair-mcp/auto/offset-en.html)

[Download the two sample parts](https://liamding.cc/mesh-repair-mcp/auto/sample-parts.zip) and run this command in the unzipped folder with [uv](https://docs.astral.sh/uv/).

```sh
uvx --from mesh-repair-mcp==0.14.2 mesh-repair auto bracket.stl --contract drawing.json
```

Open `bracket-review/report.html` to compare the original and the verified export. The same folder contains `report.json` and `repaired.stl`. Try `offset.stl` to see a failed drawing check. Auto leaves the original intact and withholds the copy.

[Auto mode](https://github.com/alphadl/mesh-repair-mcp/blob/main/docs/auto.md) defaults to cleanup and face orientation. Without supplied requirements, the verdict covers geometry alone. Add `--lang zh` for a Chinese report.

**[Explore 32 model pairs in 3D](https://liamding.cc/mesh-repair-mcp/gallery/)** · [Download the offline gallery](https://liamding.cc/mesh-repair-mcp/gallery/mesh-repair-gallery.zip) · [Illustrated tool guide](https://github.com/alphadl/mesh-repair-mcp#mcp-tools)

**[Try the browser demo](https://liamding.cc/mesh-repair-mcp/)** · **[Run in Google Colab](https://colab.research.google.com/github/alphadl/mesh-repair-mcp/blob/main/examples/plate_demo/quickstart.ipynb)** · [Hugging Face Space](https://huggingface.co/spaces/alphadl/mesh-repair-mcp) · [STL dataset](https://huggingface.co/datasets/alphadl/mesh-repair-plates) · [中文演示](https://liamding.cc/mesh-repair-mcp/?lang=zh)

**Set up the four CAD tools** · [Codex](https://liamding.cc/mesh-repair-mcp/install/#codex) · [Claude Code](https://liamding.cc/mesh-repair-mcp/install/#claude-code) · [Claude Desktop](https://liamding.cc/mesh-repair-mcp/install/#claude-desktop) · [Cursor](https://liamding.cc/mesh-repair-mcp/install/#cursor) · [VS Code](https://liamding.cc/mesh-repair-mcp/install/#vscode) · [中文安装](https://liamding.cc/mesh-repair-mcp/install/?lang=zh)

[GitHub](https://github.com/alphadl/mesh-repair-mcp) · [Releases](https://github.com/alphadl/mesh-repair-mcp/releases/latest) · [Official MCP Registry](https://registry.modelcontextprotocol.io/?q=mesh-repair-mcp) · [Glama](https://glama.ai/mcp/servers/alphadl/mesh-repair-mcp) · [MCPservers.org](https://mcpservers.org/servers/alphadl/mesh-repair-mcp) · [TensorBlock MCP Index](https://www.tensorblock.co/mcp/servers/github-alphadl-mesh-repair-mcp-e6e7f68f) · [Offline demo and models](https://liamding.cc/mesh-repair-mcp/two-hole-plate-demo.zip)

![The measured hole spacing changes from 40.50 to 40.00 mm after correcting the CAD source and exporting again.](https://raw.githubusercontent.com/alphadl/mesh-repair-mcp/main/docs/images/cad-plate.gif)

## Keep a textured GLB and recover closed geometry

```sh
mesh-repair glb-demo --out demo
mesh-repair glb demo/seam.glb --geometry-copy --out-dir pair
```

Open `pair/report.html`. A ready pair contains a textured `render.glb` and a separate `geometry.glb` for geometry tools. In MCP, request `geometry_copy=true` on `mesh_glb_audit` and require `geometry_copy.status=ready`. On 100 original GLBs, 25 of 37 seam candidates passed and 12 had self-intersections. [Workflow and limits](https://github.com/alphadl/mesh-repair-mcp/blob/main/docs/glb.md#recover-a-closed-geometry-copy) · [Per-model checks](https://liamding.cc/mesh-repair-mcp/seams/)

### Repair local crossings on a copy

```sh
python -m pip install 'mesh-repair-mcp[untangle]==0.14.2'
mesh-repair glb-demo --out local-demo
mesh-repair auto local-demo/crossing.glb --untangle --out-dir checked
```

Install the extra in the Python environment running the CLI or MCP server. In Auto, Core or Full call `mesh_auto_repair` with `untangle=true`. This requests paired copies. Add `fix_image_types=true` to correct verified JPEG or PNG declarations. Use `output_path` and `render_path` only when `status=ready` and `export_verified=true`. [Replay on 100 GLBs](https://github.com/alphadl/mesh-repair-mcp/blob/v0.14.1/benchmarks/generated/auto-glb.md)

For the dedicated GLB mode, follow its separate handoff rules. Use `geometry_copy=true` and `untangle=true` on `mesh_glb_audit` for authorized local edits. Only a `ready` geometry copy can be used downstream. Files with a `review-` prefix need human review. The base installation and default audit do not run this solver. [Supported inputs, dependencies and limits](https://github.com/alphadl/mesh-repair-mcp/blob/main/docs/glb.md#repair-local-crossings)

## Check a CAD export

Installing 0.14.2 also provides `mesh-repair-view`. Send it an STL to open a local measurement report. Add `--contract=plate.json` to compare against your own drawing. A model can be closed and still miss a tolerance.

[SolidCraft desktop and panel](https://github.com/alphadl/mesh-repair-mcp/tree/main/examples/solidcraft/desktop) · [FreeCAD macro](https://github.com/alphadl/mesh-repair-mcp/tree/main/examples/freecad) · [CadQuery and two MCP servers](https://github.com/alphadl/mesh-repair-mcp/tree/main/examples/cadquery) · [build123d pin clearance](https://github.com/alphadl/mesh-repair-mcp/tree/main/examples/build123d)

## Check four parts against one drawing

Run in a fresh directory with [uv](https://docs.astral.sh/uv/).

```sh
uvx --from mesh-repair-mcp mesh-repair cad-demo --out plate-demo
```

All four plates are watertight. Only one matches the drawing. Open
`plate-demo/report.json` to see which plate lost a hole, which has
40.5 mm spacing instead of 40 mm and which has a 4 mm bore instead of 5 mm.

## Check your own STL

Install in a virtual environment. Replace `part.stl` with your file.

```sh
python -m pip install mesh-repair-mcp
mesh-repair doctor
mesh-repair check part.stl --json
```

For dimensional checks, adapt the [drawing requirements](https://github.com/alphadl/mesh-repair-mcp/blob/main/examples/cad/plate.json) and pass `--contract requirements.json`. Use the same coordinates and units as the export. STL files carry no unit information.

## Connect an MCP client

Run `mesh-repair setup codex` in your project for the two Auto tools, `mesh_check` and `mesh_auto_repair`. Substitute `claude`, `cursor` or `vscode` to configure another client. Choose one mode per client.

| Mode | Tools | Use it for |
| --- | ---: | --- |
| `--mode auto` | 2 | File checks and conservative repair reports |
| `--mode cad` | 4 | Staged comparison and verified CAD delivery |
| `--mode core` | 5 | Both workflows in one agent session |
| `--mode full` | 48 | Preview, advanced editing and Blender |

Bare `mesh-repair-mcp` and existing full configurations keep the 48 standard tools.

For example, `mesh-repair setup codex --mode core` enables Core. To migrate an existing recognized setup, preview `mesh-repair setup codex --upgrade --mode core --dry-run`, then omit `--dry-run`. The installer probes the server before replacing settings and keeps a backup. [Upgrade guide](https://github.com/alphadl/mesh-repair-mcp/blob/main/docs/clients.md#upgrade-a-project-or-change-its-mode)

For a manual configuration with separate control over each CAD step:

```sh
mesh-repair mcp-config --cad --client codex --workspace mesh-work
```

Run this from your CAD project directory. With uvx, add `--launcher uvx` for a version-pinned launch command. Regenerate older configurations and give the agent absolute paths to exported files.

Choose `codex`, `claude`, `cursor` or `vscode`. Add the generated settings to your client and reconnect. CAD exposes `mesh_check`, `mesh_fix`, `mesh_compare` and `mesh_deliver`. Use `--core` for five tools or `--full` for the full catalog; a fresh plain `mcp-config` defaults to Auto. Explicit workspace configurations keep their previous full default.

Hole measurements cover straight circular through-bores along Z on a single flat plate. Correct misplaced holes in the CAD source and export again. A passing result covers the specified checks only. Assembly, materials and print settings require separate review.

[CAD guide](https://github.com/alphadl/mesh-repair-mcp/blob/main/docs/cad.md) · [中文指南](https://github.com/alphadl/mesh-repair-mcp/blob/main/docs/cad-zh.md) · [build123d and OpenSCAD](https://github.com/alphadl/mesh-repair-mcp/blob/main/examples/integrations/README.md) · [Report a problem](https://github.com/alphadl/mesh-repair-mcp/issues/new/choose)

## Catch a wrong hole and regenerate the part

This command starts with the right hole 0.5 mm too far out. It checks the STL, corrects the CAD parameter once and checks a fresh export against the same drawing. No input file or external CAD engine is required.

```sh
uvx --from mesh-repair-mcp==0.14.2 mesh-repair plate-loop --requirements '60 x 40 x 6 mm mounting plate, two 5 mm through holes, centers (-20,0) and (20,0) mm, spacing 40 mm, tolerance ±0.05 mm.' --right-x 20.5 --out trial
```

Open the two reports linked from `trial/trace.json`. The measured spacing changes from **40.50 mm (blocked)** to **40.00 mm (accepted)**. The [English and Chinese planning guide](https://github.com/alphadl/mesh-repair-mcp/blob/main/docs/intent.md) explains how to keep the drawing fixed. Automatic regeneration is limited to this two-bore plate recipe. For other parts, use your own CAD source and check each export.
