# Install Mesh Repair MCP in Claude Desktop

[Download mesh-repair-mcp.mcpb](https://liamding.cc/mesh-repair-mcp/install/mesh-repair-mcp.mcpb)

This is a custom extension distributed by the project. It needs a Claude Desktop
version with support for the [MCPB 0.4 uv runtime](https://github.com/modelcontextprotocol/mcpb/tree/main/examples/hello-world-uv).
The first launch needs internet access to set up Python, Mesh Repair MCP 0.3.1
and NumPy. The bundle contains the launcher and dependency declaration. It does
not include a Python environment, Blender or model files.

1. In Claude Desktop, open **Settings → Desktop app → Extensions → Manage**.
   In older layouts, open **Settings → Extensions**.
2. Choose **Advanced settings → Install Extension…** and select the downloaded
   `.mcpb` file. Review the extension and its permissions before installing.
3. Choose the **CAD export folder** containing your STL files. Enable the
   extension and check for `mesh_check`, `mesh_fix`, `mesh_compare` and
   `mesh_deliver` in a new chat.

## Try a check

Unzip the [two-hole plate demo](https://liamding.cc/mesh-repair-mcp/two-hole-plate-demo.zip)
and choose the folder containing `offset.stl` as the CAD export folder. Try this
prompt in Claude Desktop.

> Call mesh_check on offset.stl with acceptance
> `{"expected_holes":[{"center":[-20,0],"diameter":5,"tolerance":0.05},{"center":[20,0],"diameter":5,"tolerance":0.05}],"expected_hole_spacing":{"distance":40,"tolerance":0.05}}`.
> Report the measured hole spacing in millimetres. Do not repair or write files.

Expect a failed check with a measured spacing of **40.50 mm**. Try
`nominal.stl` with the same requirement for a passing check at **40.00 mm**.
STL files carry no unit information. The demo uses millimetres.

## Local access and troubleshooting

- Relative file paths start in the selected folder. Change it in extension
  settings when switching projects. This choice sets a base path. It does
  **not** restrict file access to that folder. Review absolute paths, parent
  paths and requested writes before approving tool calls.
- Sessions are stored under `~/.mesh-repair-workspace/desktop/` in separate
  subfolders keyed by the resolved project path. The four tools run locally.
  Claude receives the tool inputs and reports, which can include local paths
  and measurements. The extension leaves Blender Python execution disabled.
- If your organization restricts custom extensions or your client lacks the
  uv runtime, see [Claude's extension installation guide](https://support.claude.com/en/articles/10949351-getting-started-with-local-mcp-servers-on-claude-desktop).
  Where local MCP servers are permitted, the [manual configuration](cad.md#use-a-local-agent)
  also works. Disable any duplicate configuration for the same server.

## Build and test from source

From the repository root with the Python package installed, run

```sh
python scripts/build_mcpb.py
python -m unittest discover -s tests -p test_mcpb.py -v
```

The builder writes `dist/mesh-repair-mcp.mcpb`. Pass `--out PATH` for another
filename. The default tests unpack the archive and use the current Python
environment. To exercise the manifest's exact launch command, install `uv`
and set `MESH_REPAIR_TEST_UV=1` before running the tests. This may download
dependencies. Both tests run outside the Claude Desktop UI.
