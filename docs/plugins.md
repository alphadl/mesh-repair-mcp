# Mesh Repair in Codex and Claude Code

For GitHub Copilot CLI, see the [Mesh Repair Core plugin](../plugins/mesh-repair-core).

Choose one plugin per client. Both use local stdio and include a skill that
guides the assistant. Skip the plugin if you already configured a project
server and want to keep using it.

| I want to… | Plugin | Tools |
| --- | --- | --- |
| [Ask for a repair or a visual report](#ask-in-one-sentence) | [mesh-repair-auto](../plugins/mesh-repair-auto) | `mesh_check`, `mesh_auto_repair` |
| [Review a CAD candidate before export](#review-a-cad-export) | [mesh-repair-mcp](../plugins/mesh-repair-mcp) | `mesh_check`, `mesh_fix`, `mesh_compare`, `mesh_deliver` |

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and check
that `uvx --version` works in the environment that starts your client. The
[Auto launcher](../plugins/mesh-repair-auto/.mcp.json) and the
[CAD launcher](../plugins/mesh-repair-mcp/.mcp.json) both use
[PyPI version 0.10.0](https://pypi.org/project/mesh-repair-mcp/0.10.0/).
The first run downloads the package and its dependencies.

Your AI client receives the tool results, including local paths and
measurements. The server workspace is `~/.mesh-repair-workspace`. By default,
auto repair writes results in a new folder beside the source mesh.

## Codex

Run these commands in a terminal with a recent Codex CLI. To install the CAD
plugin instead, replace `mesh-repair-auto@alphadl-cad` on the second line
with `mesh-repair-mcp@alphadl-cad`.

```sh
codex plugin marketplace add alphadl/mesh-repair-mcp
codex plugin add mesh-repair-auto@alphadl-cad
```

If you already added this marketplace, refresh it with
`codex plugin marketplace upgrade alphadl-cad` in place of the first command.
Start a new local session and check `/mcp`. Restart the desktop app if it
was already open.

## Claude Code

Use the same plugin choice in a terminal with Claude Code. The marketplace
contains two plugins, so select one by its full name.

```sh
claude plugin marketplace add alphadl/mesh-repair-mcp
claude plugin install mesh-repair-auto@alphadl-cad
```

For an existing marketplace use `claude plugin marketplace update alphadl-cad`
in place of the first command. Start a new session and check `/mcp`. Claude
Desktop uses the [desktop extension](desktop.md).

## Ask in one sentence

Open a project with a local `part.stl` or substitute your filename. Geometry
NPZ and plain triangle OBJ files also work. Ask in either language. The
[auto-repair skill](../plugins/mesh-repair-auto/skills/auto-repair/SKILL.md)
resolves the path from your project. If the client needs a hint, begin
with “Use the auto-repair skill.”

> Fix part.stl and keep the original.

> 帮我修复 part.stl，保留原件。

The assistant can clean up the mesh and correct face orientation. Open the
returned `report.html` to compare the geometry and `report.json` for the
measurements. Expect a repaired copy only when a change was needed and the
export passed readback and verification. A healthy mesh needs no extra copy.

- **Check only** — “Just check part.stl.” or “只检查 part.stl，不要修改。”
  uses `mesh_check` without writing a report.
- **Save a report** — “Save an inspection report for part.stl without
  repairing it.” or “给 part.stl 生成一份检查报告，别修复。” writes the
  reports without exporting a mesh.
- **Check design intent** — Supply your requirements JSON or explicit targets,
  units and tolerances. Without them, the checks cover geometry alone.
  Wrong hole spacing, missing design features and other CAD errors require
  review of the source. Auto repair never fills holes or changes dimensions.

## Review a CAD export

With the four-tool CAD plugin, generate four test exports in a fresh directory.

```sh
uvx --from mesh-repair-mcp==0.10.0 mesh-repair cad-demo --out plate-demo
```

Open that project in the client and ask the following.

> Use the check-cad skill. Check plate-demo/offset.stl against plate-demo/plate.json.
> Report the required and measured hole spacing. Leave both files unchanged.

Expect `failed` with **40.50 mm** measured against **40 ± 0.05 mm**.
Repeat with `nominal.stl` for `ready`. The [check-cad skill](../plugins/mesh-repair-mcp/skills/check-cad/SKILL.md)
can then guide a repair, comparison and authorized export. Use an
[explicit project configuration](cad.md#use-a-local-agent) if you need to
bind relative paths to one project.

## Local test and removal

For a local [marketplace](../.claude-plugin/marketplace.json), replace
`alphadl/mesh-repair-mcp` in the marketplace add command with the absolute
checkout path. The launcher still uses the pinned PyPI package. Check the
installation with `codex plugin list` or `claude plugin list`.

Remove the installed plugin with the command for your client. Substitute
`mesh-repair-mcp@alphadl-cad` for the CAD plugin. Saved results remain on disk.

```sh
codex plugin remove mesh-repair-auto@alphadl-cad
```

```sh
claude plugin uninstall mesh-repair-auto@alphadl-cad
```

When you no longer use either plugin, remove the marketplace with
`codex plugin marketplace remove alphadl-cad` or
`claude plugin marketplace remove alphadl-cad`.
