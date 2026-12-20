# Install Mesh Repair MCP in Claude Desktop

Choose **Auto** for a report and a conservative repair in one call. Choose
**CAD** for separate control over the candidate, comparison and export.

| Download | Tools in a new chat | Server source |
| --- | --- | --- |
| [Mesh Repair Auto (preview)](https://liamding.cc/mesh-repair-mcp/auto/mesh-repair-auto.mcpb) | `mesh_check`, `mesh_auto_repair` | A specific GitHub commit pinned in the bundle |
| [Mesh Repair MCP (CAD)](https://liamding.cc/mesh-repair-mcp/install/mesh-repair-mcp.mcpb) | `mesh_check`, `mesh_fix`, `mesh_compare`, `mesh_deliver` | PyPI 0.3.1 |

Both bundles are custom extensions distributed by the project. They need a
Claude Desktop version with support for the [MCPB 0.4 uv runtime](https://github.com/modelcontextprotocol/mcpb/tree/main/examples/hello-world-uv).
The first launch needs internet access to set up Python, the server and NumPy.
Auto also needs access to GitHub to download the pinned source archive. The
bundles contain launchers and dependency declarations. Python environments,
Blender and model files are separate.

1. Open **Settings → Desktop app → Extensions → Manage**. In older layouts,
   open **Settings → Extensions**.
2. Choose **Advanced settings → Install Extension…** and select the downloaded
   `.mcpb` file. Review the extension and its permissions before installing.
3. Choose the **CAD export folder** containing your meshes. Enable the
   extension and check for its tools in a new chat. Both extensions expose
   `mesh_check`, so enable one at a time to avoid duplicate names.

## Try a check with either extension

Unzip the [two-hole plate demo](https://liamding.cc/mesh-repair-mcp/two-hole-plate-demo.zip)
and choose the folder containing `offset.stl` as the CAD export folder. Try this
prompt in Claude Desktop.

> Call mesh_check on offset.stl with acceptance
> `{"expected_holes":[{"center":[-20,0],"diameter":5,"tolerance":0.05},{"center":[20,0],"diameter":5,"tolerance":0.05}],"expected_hole_spacing":{"distance":40,"tolerance":0.05}}`.
> Report the measured hole spacing in millimetres. Do not repair or write files.

Expect a failed check with a measured spacing of **40.50 mm**. Try
`nominal.stl` with the same requirement for a passing check at **40.00 mm**.
STL files carry no unit information. The demo uses millimetres.

## Get a visual report with Auto

> Call mesh_auto_repair on offset.stl with the same acceptance criteria,
> mode="inspect" and language="en". Return the HTML report path and explain
> which requirement failed.

The tool writes `report.html` and `report.json` in a new directory beside the
input. For a Chinese report, use `language="zh"`. To choose the destination,
provide a fresh `output_dir`. Inspection writes reports only.

Use `mode="repair"` for a conservative cleanup and face orientation check.
Auto preserves the source. It cannot move a hole to meet a dimension. A
healthy mesh may need no copy, and a failed check may require editing the
CAD model. Use a repaired file only when `export_verified` is true and
`output_path` is present. Without acceptance criteria, a ready result covers
geometry alone.

## Local access and troubleshooting

- Relative paths start in the selected folder. Change it in extension settings
  when switching projects. This choice sets a base path. It does **not**
  restrict file access to that folder. Review absolute paths, parent paths
  and requested writes before approving tool calls.
- Sessions are stored under `~/.mesh-repair-workspace/desktop/` for CAD and
  `~/.mesh-repair-workspace/desktop-auto/` for Auto, in separate subfolders
  keyed by the resolved project path. Both servers run locally. Claude receives
  the tool inputs and results, which can include local paths and measurements.
  Both extensions leave Blender Python execution disabled.
- If your organization restricts custom extensions or your client lacks the
  uv runtime, see [Claude's extension installation guide](https://support.claude.com/en/articles/10949351-getting-started-with-local-mcp-servers-on-claude-desktop).
  Where local MCP servers are permitted, the [manual CAD configuration](cad.md#use-a-local-agent)
  also works. Disable any duplicate configuration for the same server.

## Build and test from source

From the repository root with the Python package installed, run

```sh
python scripts/build_mcpb.py
python -m unittest discover -s tests -p test_mcpb.py -v
```

The default build writes `dist/mesh-repair-mcp.mcpb`. Pass `--out PATH` for
another filename. To build `dist/mesh-repair-auto.mcpb`, check out a reviewed
commit that is publicly available on GitHub and supports `--auto`. The builder
accepts only a full lowercase 40-digit commit hash and works offline.

```sh
revision=$(git rev-parse HEAD)
python scripts/build_mcpb.py --auto --revision "$revision"
```

The default tests unpack the archives and use the current Python environment.
To exercise the manifests' exact launch commands, install `uv` and run the
following in the same shell. This can download dependencies and the pinned
GitHub archive. The tests run outside the Claude Desktop UI.

```sh
MESH_REPAIR_TEST_UV=1 MESH_REPAIR_TEST_AUTO_REVISION="$revision" \
  python -m unittest discover -s tests -p test_mcpb.py -v
```
