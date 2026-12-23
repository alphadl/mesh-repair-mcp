# Connect a CAD client

For a repair and a visual report in one request, choose the
[Auto installer](https://liamding.cc/mesh-repair-mcp/auto/) or use its
[project setup and removal commands](auto.md#set-up-or-remove-a-project-server).
For both Auto and CAD, see [five tools in one project](#five-tools-in-one-project). The quick starts below cover the four-tool CAD workflow.

Choose one setup per client. Duplicates can expose the same tools twice.
The [client picker](https://liamding.cc/mesh-repair-mcp/install/) uses the
[0.6.0 package on PyPI](https://pypi.org/project/mesh-repair-mcp/0.6.0/) and works without cloning the repository. Install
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

<a id="install-for-one-project-from-source"></a>

## Install for one project

In your **CAD project** directory, run the following. Replace `codex` with
`claude`, `cursor` or `vscode` as needed. Use the same project directory and
launcher when you uninstall.

```sh
uvx --from mesh-repair-mcp==0.6.0 mesh-repair setup codex --mode cad --launcher uvx --dry-run
uvx --from mesh-repair-mcp==0.6.0 mesh-repair setup codex --mode cad --launcher uvx
```

The first command shows the destination and proposed entry. The second starts
a temporary CAD server, checks all four tool names and calls `mesh_check` twice.
It verifies that a 40.00 mm sample passes and a 40.50 mm sample fails against
the same 40 ± 0.05 mm requirement. If the probe fails, the configuration stays
unchanged. Review and approve the server in your client, then
[verify in a new chat](#verify-in-a-new-chat).

To test the server without configuring a client, run
`uvx --from mesh-repair-mcp==0.6.0 mesh-repair doctor --mcp --mode cad --launcher uvx`.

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
- The installer records the absolute path to `uvx`. If you prefer a persistent
  Python 3.10+ environment, install `mesh-repair-mcp==0.6.0` there, run
  `mesh-repair setup codex --mode cad --launcher python` and keep that
  environment available.
- Existing TOML comments and unrelated settings are retained. Strict JSON may
  be reformatted. On a conflict, symbolic link, invalid file or commented JSON,
  review your client settings and [merge manually](cad.md#use-a-local-agent).
  Remove any old global registration separately using the client's own controls.

To remove the unchanged project entry created with `uvx`, run the following
in the same project. Your meshes and sessions remain in place. For the
persistent Python setup, use `mesh-repair uninstall codex --mode cad --launcher python`
in the original environment.

```sh
uvx --from mesh-repair-mcp==0.6.0 mesh-repair uninstall codex --mode cad --launcher uvx
```

## Verify in a new chat

Generate the [four plates](cad.md) in a fresh directory.

```sh
uvx --from mesh-repair-mcp==0.6.0 mesh-repair cad-demo --out plate-demo
```

In the project containing `plate-demo`, ask the client the following.

> Find plate-demo/offset.stl and plate-demo/plate.json in this project.
> Resolve their absolute paths. Call mesh_check with the absolute STL path
> and the JSON object as acceptance. Report the actual input path, verdict
> and hole spacing. Leave the files untouched.

Expect `failed` and **40.50 mm** instead of **40.00 mm**. Check `nominal.stl`
with the same criteria for `ready`. If you see 47 tools, reconnect with
`--cad`. If a file is missing, check that the exporter and server can both
read that path, especially when using a container or a remote editor.


## Five tools in one project

Use Core when one agent needs both a one-step report and staged delivery. The 0.6.0 wheel on PyPI does not support this mode. Install the reviewed checkout into a persistent virtual environment with `python -m pip install .`, then run these commands from the target project in that environment.

```sh
mesh-repair doctor --mcp --mode core --launcher python
mesh-repair setup codex --mode core --launcher python --dry-run
mesh-repair setup codex --mode core --launcher python
```

Replace `codex` with `claude`, `cursor` or `vscode` as needed. Reconnect and check the names below. To remove only the matching entry from the same project and environment, run `mesh-repair uninstall codex --mode core --launcher python`. To generate a configuration without installing it, use `mesh-repair mcp-config --core --launcher python`.

| Mode | File and session tools | Use it for |
| --- | --- | --- |
| Auto | `mesh_check`, `mesh_auto_repair` | Read-only checks or a report and verified copy |
| CAD | `mesh_check`, `mesh_fix`, `mesh_compare`, `mesh_deliver` | Compare a staged candidate before delivery |
| Core | All five above | Pick the appropriate path for each job |
| Full | All 47 standard tools | Preview, advanced sessions, Blender and other workflows |

In this checkout, `setup` defaults to Auto, `install` defaults to CAD and a fresh `mcp-config` defaults to Auto. Pass `--full` to generate the full configuration. An explicit workspace with no mode, bare `mesh-repair-mcp` and existing full configurations still expose the full set. The additional code execution tool remains off unless explicitly enabled in Full.

### Run the same five tools in a container

Build locally from the repository root. This example mounts only a directory of test inputs, read-only.

```sh
docker build -t mesh-repair-local .
docker run --rm -i --network none -v "$PWD/samples:/data:ro" mesh-repair-local
```

Connect the client over stdio. Use paths inside the container such as `/data/plate.stl`. The image runs as UID 10001 and resolves relative project inputs under `/data`. For reports and delivered copies, mount a separate directory writable by that UID at `/out` and specify a fresh output path there. The default workspace is ephemeral. Mount persistent storage at `/home/mesh` if sessions must survive container replacement. To use all standard tools, append `--full` to the image name and pass absolute paths. No image publication is required.
