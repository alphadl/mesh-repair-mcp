# Repair a copy and review the result

**[Set up Auto](https://liamding.cc/mesh-repair-mcp/auto/)** · [中文安装](https://liamding.cc/mesh-repair-mcp/auto/?lang=zh) · [Download the two samples](https://liamding.cc/mesh-repair-mcp/auto/sample-parts.zip)

Auto is a preview pinned to [source revision 1b81f617](https://github.com/alphadl/mesh-repair-mcp/tree/1b81f61777dd3f89bf52923e87e7193276f0b5ff). The [PyPI 0.3.1 setup](clients.md) still offers the four separate CAD tools. Choose one setup per client.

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

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and run this command in the unzipped folder. First use needs internet access for the pinned GitHub source and dependencies.

```sh
uvx --from https://github.com/alphadl/mesh-repair-mcp/archive/1b81f61777dd3f89bf52923e87e7193276f0b5ff.zip mesh-repair auto bracket.stl --contract drawing.json
```

Open `bracket-review/report.html` offline to compare views and measurements. The same folder contains `report.json` and, for this example, `repaired.stl`. Repeating the command creates `bracket-review-2`, then `bracket-review-3`. Use `--out-dir PATH` to choose a new directory. Avoid symlinks.

- Add `--inspect-only` to generate reports without attempting a repair, or `--lang zh` for Chinese.
- Add `--json` for automation. Exit codes are `0` ready, `1` failed, `2` input or execution error and `3` needs review. An error can occur before reports are created.
- Only deliver a copy when `export_verified` is true and `output_path` is present. An already healthy input needs no copy. A blocked repair can still show the candidate in the report.

## Set up or remove a project server

For [Codex](https://liamding.cc/mesh-repair-mcp/auto/#codex) and [Claude Code](https://liamding.cc/mesh-repair-mcp/auto/#claude-code), the macOS and Windows launchers prompt for a project folder. If your system blocks unsigned scripts, use the terminal command below. [Cursor](https://liamding.cc/mesh-repair-mcp/auto/#cursor) and [VS Code](https://liamding.cc/mesh-repair-mcp/auto/#vscode) also offer editor links. [Claude Desktop](desktop.md) uses its own extension. For a guided workflow in Codex or Claude Code, choose the [Auto plugin](plugins.md) as your setup method.

From your project folder, run the following command. Replace `codex` with `claude`, `cursor` or `vscode` as needed. Append `--dry-run` to preview the settings without starting the server or editing the project.

```sh
uvx --from https://github.com/alphadl/mesh-repair-mcp/archive/1b81f61777dd3f89bf52923e87e7193276f0b5ff.zip mesh-repair setup codex --mode auto --source-revision 1b81f61777dd3f89bf52923e87e7193276f0b5ff
```

The project installer tests both tools before writing [client settings](clients.md#install-for-one-project-from-source). It stops on a conflicting entry. Review and approve the server in your client. Keep both revision pins so the installer and the registered server use the same build.

To remove the unchanged project entry, use the same folder, client and `uvx` installation. For an editor link, plugin or desktop extension, remove it in the client that installed it.

```sh
uvx --from https://github.com/alphadl/mesh-repair-mcp/archive/1b81f61777dd3f89bf52923e87e7193276f0b5ff.zip mesh-repair uninstall codex --mode auto --source-revision 1b81f61777dd3f89bf52923e87e7193276f0b5ff
```

## Scope and safeguards

Auto handles STL, geometry NPZ and plain triangle OBJ files without groups, materials, texture coordinates or normals. Use the default `solid` profile for a closed part and `--profile surface` for an intentionally open sheet. Repairs are limited to cleanup and face orientation. Auto checks that the indexed surface is preserved, reopens the saved file and repeats acceptance checks before releasing a copy. It leaves holes and design changes for review. A passing result covers only the checks performed.

For MCP calls, use absolute local paths unless the server has a project folder. The project folder resolves relative paths and does not restrict access to other paths. Your assistant receives paths and measurements. Pass the contents of the requirements file as the `acceptance` object. Use `mesh_check` for a read-only check or `mesh_auto_repair` with `mode="inspect"` to save reports without a repair.

Maintainers can rebuild the setup page, launchers, extension, samples, reports and checksums from an installed checkout with `python scripts/build_auto_page.py <new-folder>`. The [builder](../scripts/build_auto_page.py) reads the revision from the Auto plugin.
