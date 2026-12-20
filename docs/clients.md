# Connect a CAD client

For a repair and a visual report in one request, choose the
[Auto preview](https://liamding.cc/mesh-repair-mcp/auto/) or use its
[project setup and removal commands](auto.md#set-up-or-remove-a-project-server).
The instructions below cover the four-tool CAD workflow.

Choose one setup per client. Duplicates can expose the same tools twice.
The [client picker](https://liamding.cc/mesh-repair-mcp/install/) uses the
released 0.3.1 package and works without cloning the repository. Install
[uv](https://docs.astral.sh/uv/getting-started/installation/) for the
`uvx` commands. On first use it may need to download Python and dependencies.

| Client | Fastest start | Check after setup |
| --- | --- | --- |
| [Codex](https://liamding.cc/mesh-repair-mcp/install/#codex) | Open the setup request, review and send it, or copy the CLI command | Open a new session and check `/mcp` |
| [Claude Code](https://liamding.cc/mesh-repair-mcp/install/#claude-code) | Run the command in the CAD project for a private local registration | Check `/mcp` in that project |
| [Claude Desktop](desktop.md) | Download the extension, review it and choose the CAD export folder | Check the tools in a new chat |
| [Cursor](https://liamding.cc/mesh-repair-mcp/install/#cursor) | Select **Open in Cursor** and review the settings | Enable the server in Tools & MCP |
| [VS Code](https://liamding.cc/mesh-repair-mcp/install/#vscode) | Select **Open in VS Code** and review the settings | Run **MCP: List Servers** |

For a guided workflow, choose one [Codex or Claude Code plugin](plugins.md).
`mesh-repair-auto` includes the `auto-repair` skill for repairs and reports.
`mesh-repair-mcp` includes `check-cad` for the four-tool workflow. If a
browser blocks an app link, use the corresponding picker's terminal command
or manual settings.

When copying a template from the [TensorBlock MCP Index](https://www.tensorblock.co/mcp/servers/github-alphadl-mesh-repair-mcp-e6e7f68f),
replace any `/absolute/path/to/mesh-work` placeholder with a writable folder
on your machine. If you already connected this server through the picker,
skip the template to avoid registering it twice.

## Install for one project from source

The `install`, `uninstall` and `doctor --mcp` commands below are new in this
checkout. They are unavailable in the 0.3.1 PyPI package. Install this checkout
in a persistent Python 3.10+ virtual environment with `python -m pip install .`.
In your **CAD project** directory, run the following. Replace `codex` with
`claude`, `cursor` or `vscode` as needed.

```sh
mesh-repair install codex --dry-run
mesh-repair install codex
```

The preview lists the destination and proposed entry. Installation launches
a temporary CAD server, checks all four tool names and asks `mesh_check` to
reject a 40.50 mm fixture against a 40.00 mm requirement. A failed check
leaves the configuration untouched. Repeat the installation to test the
launcher again or run `mesh-repair doctor --mcp` without configuring a client.
This tests the launcher and protocol. Review and approve the server inside
your client for the final check below.

| Client | File under the project root | First use |
| --- | --- | --- |
| `codex` | `.codex/config.toml` | Codex loads this only for trusted projects |
| `claude` | `.mcp.json` | Review the project server in Claude Code |
| `cursor` | `.cursor/mcp.json` | Open the project folder in Cursor |
| `vscode` | `.vscode/mcp.json` | Open the project folder in VS Code |

- Use `--project-dir PATH` to target an existing directory. Generated paths
  are machine-specific. Keep those settings out of shared commits.
- Sessions live under `~/.mesh-repair-workspace/`, keyed by the project path.
  The project directory resolves relative paths. Absolute paths can still reach files outside it.
  Confirm paths and tool calls. The client sees arguments and results, including
  measurements and paths.
- Keep the original virtual environment, or choose `--launcher uvx` to use the
  pinned PyPI server. If a GUI cannot find uvx, start it with the right PATH
  or use the project installer, which records the absolute executable path.
- Existing TOML comments and unrelated settings are retained. Strict JSON may
  be reformatted. On a conflict, symbolic link, invalid file or commented JSON,
  review your client settings and [merge manually](cad.md#use-a-local-agent).
  Remove any old global registration separately using the client's own controls.
- To remove an unchanged entry, use the same environment, launcher and
  directory, for example `mesh-repair uninstall codex --dry-run` and then
  `mesh-repair uninstall codex`. Your meshes and sessions remain in place.

## Verify in a new chat

Create the [four plates](cad.md) first. In the project containing `plate-demo`,
ask the client the following.

> Find plate-demo/offset.stl and plate-demo/plate.json in this project.
> Resolve their absolute paths. Call mesh_check with the absolute STL path
> and the JSON object as acceptance. Report the actual input path, verdict
> and hole spacing. Leave the files untouched.

Expect `failed` and **40.50 mm** instead of **40.00 mm**. Check `nominal.stl`
with the same criteria for `ready`. If you see 47 tools, reconnect with
`--cad`. If a file is missing, check that the exporter and server can both
read that path, especially when using a container or a remote editor.
