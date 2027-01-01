# Repair a copy and review the result

[Read an Auto verdict](compatibility.md) · [Report an unexpected result](https://github.com/alphadl/mesh-repair-mcp/issues/new?template=mesh-report.yml)

**[Set up Auto](https://liamding.cc/mesh-repair-mcp/auto/)** · [中文安装](https://liamding.cc/mesh-repair-mcp/auto/?lang=zh) · [Download the two samples](https://liamding.cc/mesh-repair-mcp/auto/sample-parts.zip)

Auto and [CAD mode](clients.md) use the same [0.14.2 package on PyPI](https://pypi.org/project/mesh-repair-mcp/0.14.2/). Choose Auto for one request with an offline report, or CAD for separate control over the candidate, comparison and export. Enable one setup per client.

## Restore known missing faces

Use a local STL, plain triangle OBJ or geometry NPZ, in the same model units and coordinate frame as your approved export. For a repair without a reference, run `mesh-repair auto part.stl`. That leaves openings alone. A reference can resolve missing deviation evidence and, with explicit authorization, identify the precise triangles to restore.

1. Download the [damaged sample](https://liamding.cc/mesh-repair-mcp/gallery/cases/missing-collar/before.obj) and [approved sample](https://liamding.cc/mesh-repair-mcp/gallery/cases/missing-collar/after.obj) to the same folder, or substitute two files from your own project.
2. Run `mesh-repair auto before.obj --reference after.obj --inspect-only`. The damaged collar should exit 1. It has two components and 96 boundary edges. Read the report before requesting any repair.
3. If the reference is the intended solid, run `mesh-repair auto before.obj --reference after.obj --restore-missing`. This example retains 480 triangles, adds 96, and reopens as one closed component of genus 1 with its through-bore intact. [English report](https://liamding.cc/mesh-repair-mcp/auto/collar-en.html) · [中文报告](https://liamding.cc/mesh-repair-mcp/auto/collar-zh.html)

For an authorized repair, the equivalent `mesh_auto_repair` arguments in an Auto, Core or Full project are

```json
{
  "input_path": "before.obj",
  "reference_path": "after.obj",
  "restore_missing": true,
  "acceptance": {"expected_components": 1, "expected_genus": 1}
}
```

Use absolute paths without a configured project directory. In Python pass the same keywords to `mesh_repair_advanced.auto_repair.auto_repair`. The input and reference must be distinct local files. Auto checks the original file hashes before releasing a new copy. Inspect `reference`, `restoration`, `face_changes` and the final checks in `report.json`. The cleanup guard applies before adding any faces.

**Comparison alone** adds zero distance and zero normal-angle limits unless you supply a deviation constraint. Existing drawing checks and search budgets still apply. An exact oriented triangle match can clear these bounds. A sampled result can find a violation, but cannot prove a pass. Omitting a required reference keeps the check unresolved.

**Restoration** requires repair mode and the solid profile. The reference must independently pass geometry and absolute drawing checks. After conservative cleanup, each referenced position must have a unique, exactly equal partner. Every retained triangle must match a reference triangle up to winding. Face order and index labels may differ. The result uses existing positions and appends only missing reference faces, subject to the face growth limit. Both the candidate and reopened file must match the complete oriented reference and satisfy the contract. A rescaled model, a different tessellation or missing vertex positions cannot justify a patch. No nearest-neighbor snapping or hole classification is performed.

For an additional check in the target application, [reopen your file in Blender](blender-user-asset.md). Blender may reduce coordinate precision. A discrepancy can block delivery even if the on-disk copy passed.

## Static GLB files

Auto accepts a static GLB through the CLI, Python and `mesh_auto_repair` in Auto, Core and Full. With no copy options it runs strict geometry checks and attempts conservative index cleanup. For reports without repair use `--inspect-only` or `mode="inspect"`. GLB does not accept CAD drawing constraints, references, missing-face restoration or surface mode.

For an authorized local crossing repair, run the following commands in a fresh folder.

```sh
uvx --from mesh-repair-mcp==0.14.2 mesh-repair glb-demo --out demo
uvx --from 'mesh-repair-mcp[untangle]==0.14.2' mesh-repair auto demo/crossing.glb --untangle --fix-image-types --out-dir checked
```

Start an MCP server with `uvx --from 'mesh-repair-mcp[untangle]==0.14.2' mesh-repair-mcp --auto --project-dir /absolute/project`. The default base installation keeps the solver optional. For a file under that project, call `mesh_auto_repair` with these arguments.

```json
{
  "input_path": "demo/crossing.glb",
  "output_dir": "checked-mcp",
  "untangle": true,
  "fix_image_types": true
}
```

- `geometry_copy=true` requests a separate geometry and render pair from exact seams. In Auto, `untangle=true` implies this option and permits local position changes only if the closed copy has confirmed crossings. The [dedicated audit workflow](glb.md#repair-local-crossings) takes both flags explicitly.
- Optional `fix_image_types=true` verifies JPEG or PNG decoding before fixing a declaration on a copy. It requires either copy option. Auto withholds both top-level paths if a mismatch remains, even when the shape alone passed.
- Read Auto's `status` and `export_verified` together. Only a ready verified pair exposes `output_path` for the closed geometry and `render_path` for the visual copy. Inspect `geometry_copy.untangle` for changed positions, limits and checks. A render-only correction or a review file never qualifies as a verified pair.
- The exit codes are 0 for ready, 1 for failed, 3 for needs review and 2 for an input error. Auto's saved JSON and its response use the same `status`. The original scoped index result is `glb_status`. For a pair, `delivery_status` describes the original input separately. A repaired copy does not change that verdict. The standalone GLB audit retains its own schema.

[100-file Auto replay](../benchmarks/generated/auto-glb.md) · [Why 096 stays in review](../benchmarks/generated/096.md)

Open the [face changes table](face-changes.md) to see which original triangles were removed or reversed. A separate section shows confirmed or ambiguous contact pairs when a search cannot clear the mesh. Each ID belongs to the input or candidate specified in that section.

## Try one request

Unzip the samples into your project. Choose your client on the setup page, review the requested changes and start a new chat in that project. Look for `mesh_auto_repair` and `mesh_check`. If your assistant cannot read `drawing.json`, paste its contents with the request.

> Repair bracket.stl against drawing.json, keep the original and give me the visual report and any verified copy.

Try the same request with `offset.stl`. Both samples use millimetres.

| Sample | Expected result |
| --- | --- |
| [bracket.stl report](https://liamding.cc/mesh-repair-mcp/auto/bracket-en.html) | Auto removes a duplicate face and corrects winding. The reopened copy passes at 40.00 mm hole spacing. |
| [offset.stl report](https://liamding.cc/mesh-repair-mcp/auto/offset-en.html) | The holes are 40.50 mm apart, 0.45 mm beyond the upper limit of 40.05 mm. No copy is delivered. Correct the CAD source and export again. |

For your own part, try “Fix part.stl and give me a report.” Without declared requirements, the verdict covers geometry alone. Supply the [acceptance criteria](cad.md) to check design intent. STL carries no units, so express all targets and tolerances in model units.

## Run without a client

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and run this command in the unzipped folder. The first run downloads the package and its dependencies from PyPI.

```sh
uvx --from mesh-repair-mcp==0.14.2 mesh-repair auto bracket.stl --contract drawing.json
```

Open `bracket-review/report.html` offline to compare views and measurements. The same folder contains `report.json` and, for this example, `repaired.stl`. Repeating the command creates `bracket-review-2`, then `bracket-review-3`. Use `--out-dir PATH` to choose a new directory. Avoid symlinks.

- Add `--inspect-only` to generate reports without attempting a repair, or `--lang zh` for Chinese.
- Add `--json` for automation. Exit codes are `0` ready, `1` failed, `2` input or execution error and `3` needs review. An error can occur before reports are created.
- Only deliver a copy when `export_verified` is true and `output_path` is present. An already healthy input needs no copy. A blocked repair can still show the candidate in the report.

## Set up or remove a project server

For [Codex](https://liamding.cc/mesh-repair-mcp/auto/#codex) and [Claude Code](https://liamding.cc/mesh-repair-mcp/auto/#claude-code), the macOS and Windows launchers prompt for a project folder. If your system blocks unsigned scripts, use the terminal command below. [Cursor](https://liamding.cc/mesh-repair-mcp/auto/#cursor) and [VS Code](https://liamding.cc/mesh-repair-mcp/auto/#vscode) also offer editor links. [Claude Desktop](desktop.md) uses its own extension. For a guided workflow in Codex or Claude Code, choose the [Auto plugin](plugins.md) as your setup method.

With [uv](https://docs.astral.sh/uv/getting-started/installation/) installed, run this command in your project folder. Replace `codex` with `claude`, `cursor` or `vscode` as needed. Append `--dry-run` to preview the settings without starting the server or editing the project.

```sh
uvx --from mesh-repair-mcp==0.14.2 mesh-repair setup codex --mode auto --launcher uvx
```

The installer starts a temporary server and checks two plates against the same drawing. It then repairs a third mesh, verifies the exported copy and checks the reports before writing [client settings](clients.md#install-for-one-project). The `uvx` launcher keeps the registered server on the same package version. Review and approve the server in your client.

Reinstalling the same entry repeats the checks. To update a recognized installation or switch from Auto to Core, use `setup codex --upgrade --mode core --launcher uvx --dry-run`, then repeat without `--dry-run`. The new server is tested before replacing the configuration, and the result links a backup of the original file. [Upgrade rules and rollback](clients.md#upgrade-a-project-or-change-its-mode) explain how receipts protect hand-edited settings. Unknown configurations still require a manual merge. To test the new server without writing project settings, run `uvx --from mesh-repair-mcp==0.14.2 mesh-repair doctor --mcp --mode auto --launcher uvx`.

To remove the unchanged project entry, use the same folder, client and `uvx` installation. For an editor link, plugin or desktop extension, remove it in the client that installed it.

```sh
uvx --from mesh-repair-mcp==0.14.2 mesh-repair uninstall codex --mode auto --launcher uvx
```

## Scope and safeguards

Auto handles STL, geometry NPZ and plain triangle OBJ files without groups, materials, texture coordinates or normals. Use the default `solid` profile for a closed part and `--profile surface` for an intentionally open sheet. Default repairs are limited to cleanup and face orientation. Auto checks that the indexed surface is preserved, reopens the saved file and repeats acceptance checks before releasing a copy. Only explicit reference restoration can add triangles. Other openings and design changes stay unresolved. A passing result covers only the checks performed.

When repairing an STL, Auto keeps binary STL if its float32 coordinates are exact. Otherwise it writes round-trip ASCII and checks every retained corner. On export, inspect `stl_readback.encoding`, `exact_coordinates` and `max_vertex_displacement`. Auto withholds a copy if readback moves the surface. An application importing the copy may still round coordinates. Supply dimension limits and check the target application separately.

For MCP calls, use absolute local paths unless the server has a project folder. The project folder resolves relative paths. Absolute paths may reach files outside it. Your assistant receives paths and measurements. Pass the contents of the requirements file as the `acceptance` object. Use `mesh_check` for a read-only check or `mesh_auto_repair` with `mode="inspect"` to save reports without a repair.

Maintainers can rebuild the setup page, launchers, extension, samples, reports and checksums from an installed checkout with `python scripts/build_auto_page.py <new-folder>`. Check the [release guide](release.md#publish-a-verified-version) before publishing the generated page.
