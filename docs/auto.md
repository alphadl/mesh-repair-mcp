# Repair a copy and review the result

**[Set up Auto](https://liamding.cc/mesh-repair-mcp/auto/)** · [中文安装](https://liamding.cc/mesh-repair-mcp/auto/?lang=zh) · [Download the two samples](https://liamding.cc/mesh-repair-mcp/auto/sample-parts.zip)

Auto and [CAD mode](clients.md) use the same [0.10.0 package on PyPI](https://pypi.org/project/mesh-repair-mcp/0.10.0/). Choose Auto for one request with an offline report, or CAD for separate control over the candidate, comparison and export. Enable one setup per client.

## Static GLB files

The CLI routes `mesh-repair auto model.glb` to strict GLB inspection and conservative index cleanup. Add `--inspect-only` to disable cleanup. Auto uses the geometry verdict for its exit code and console JSON `status` (0 ready, 1 failed, 3 needs review, 2 input error). The scoped inspection result appears as `glb_status` and as `status` in the stored GLB report. Use `delivery_status` in either record. CAD constraints and profiles are rejected for GLB. For the MCP server choose [GLB or Full](clients.md#glb-only) and use `mesh_glb_audit`.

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
uvx --from mesh-repair-mcp==0.10.0 mesh-repair auto bracket.stl --contract drawing.json
```

Open `bracket-review/report.html` offline to compare views and measurements. The same folder contains `report.json` and, for this example, `repaired.stl`. Repeating the command creates `bracket-review-2`, then `bracket-review-3`. Use `--out-dir PATH` to choose a new directory. Avoid symlinks.

- Add `--inspect-only` to generate reports without attempting a repair, or `--lang zh` for Chinese.
- Add `--json` for automation. Exit codes are `0` ready, `1` failed, `2` input or execution error and `3` needs review. An error can occur before reports are created.
- Only deliver a copy when `export_verified` is true and `output_path` is present. An already healthy input needs no copy. A blocked repair can still show the candidate in the report.

## Set up or remove a project server

For [Codex](https://liamding.cc/mesh-repair-mcp/auto/#codex) and [Claude Code](https://liamding.cc/mesh-repair-mcp/auto/#claude-code), the macOS and Windows launchers prompt for a project folder. If your system blocks unsigned scripts, use the terminal command below. [Cursor](https://liamding.cc/mesh-repair-mcp/auto/#cursor) and [VS Code](https://liamding.cc/mesh-repair-mcp/auto/#vscode) also offer editor links. [Claude Desktop](desktop.md) uses its own extension. For a guided workflow in Codex or Claude Code, choose the [Auto plugin](plugins.md) as your setup method.

With [uv](https://docs.astral.sh/uv/getting-started/installation/) installed, run this command in your project folder. Replace `codex` with `claude`, `cursor` or `vscode` as needed. Append `--dry-run` to preview the settings without starting the server or editing the project.

```sh
uvx --from mesh-repair-mcp==0.10.0 mesh-repair setup codex --mode auto --launcher uvx
```

The installer starts a temporary server and checks two plates against the same drawing. It then repairs a third mesh, verifies the exported copy and checks the reports before writing [client settings](clients.md#install-for-one-project). The `uvx` launcher keeps the registered server on the same package version. Review and approve the server in your client.

Reinstalling the same entry repeats the checks. To update a recognized installation or switch from Auto to Core, use `setup codex --upgrade --mode core --launcher uvx --dry-run`, then repeat without `--dry-run`. The new server is tested before replacing the configuration, and the result links a backup of the original file. [Upgrade rules and rollback](clients.md#upgrade-a-project-or-change-its-mode) explain how receipts protect hand-edited settings. Unknown configurations still require a manual merge. To test the new server without writing project settings, run `uvx --from mesh-repair-mcp==0.10.0 mesh-repair doctor --mcp --mode auto --launcher uvx`.

To remove the unchanged project entry, use the same folder, client and `uvx` installation. For an editor link, plugin or desktop extension, remove it in the client that installed it.

```sh
uvx --from mesh-repair-mcp==0.10.0 mesh-repair uninstall codex --mode auto --launcher uvx
```

## Scope and safeguards

Auto handles STL, geometry NPZ and plain triangle OBJ files without groups, materials, texture coordinates or normals. Use the default `solid` profile for a closed part and `--profile surface` for an intentionally open sheet. Repairs are limited to cleanup and face orientation. Auto checks that the indexed surface is preserved, reopens the saved file and repeats acceptance checks before releasing a copy. It leaves holes and design changes for review. A passing result covers only the checks performed.

For MCP calls, use absolute local paths unless the server has a project folder. The project folder resolves relative paths. Absolute paths may reach files outside it. Your assistant receives paths and measurements. Pass the contents of the requirements file as the `acceptance` object. Use `mesh_check` for a read-only check or `mesh_auto_repair` with `mode="inspect"` to save reports without a repair.

Maintainers can rebuild the setup page, launchers, extension, samples, reports and checksums from an installed checkout with `python scripts/build_auto_page.py <new-folder>`. Check the [release guide](release.md#publish-a-verified-version) before publishing the generated page.
