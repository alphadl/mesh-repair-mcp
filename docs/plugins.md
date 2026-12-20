# Install the CAD plugin

Use this option to get the four local CAD tools **and** a guided check in
Codex or Claude Code. If you already configured `mesh-repair-mcp` manually or
through a project installer, choose one method per client to avoid duplicates.

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and
make sure `uvx --version` works in the environment that starts your client.
The first launch may download the pinned Python package and NumPy. The
[server definition](../plugins/mesh-repair-mcp/.mcp.json) uses local stdio
and stores sessions in `~/.mesh-repair-workspace`. Your AI client receives
tool results, which can include local paths and measurements.

## Codex

Run these commands in a terminal with a recent Codex CLI.

```sh
codex plugin marketplace add alphadl/mesh-repair-mcp
codex plugin add mesh-repair-mcp@alphadl-cad
```

Start a new local session and check `/mcp`. Restart the desktop app if it
was already open. This is a [repository marketplace](https://developers.openai.com/plugins/build/plugins).
Codex [install links](https://learn.chatgpt.com/docs/app/commands#plugin-install)
require an already registered marketplace.

## Claude Code

In [Claude Code 2.1.337 or later](https://code.claude.com/docs/en/plugins/install#install-from-a-git-address),
type `/plugin install` and paste the repository name. Review the
[plugin](../plugins/mesh-repair-mcp) first because this installs at user
scope without another confirmation.

```text
/plugin install alphadl/mesh-repair-mcp
```

For older clients with marketplace support, run these commands in a terminal.

```sh
claude plugin marketplace add alphadl/mesh-repair-mcp
claude plugin install mesh-repair-mcp@alphadl-cad
```

Open a new session. Check `/mcp` and try `/mesh-repair-mcp:check-cad`.
For Claude Desktop use the [desktop extension](desktop.md).

## Try the same check in either client

From your project directory, generate four test exports in a fresh directory.

```sh
uvx --from mesh-repair-mcp==0.3.1 mesh-repair cad-demo --out plate-demo
```

Open that project in the client and ask the following.

> Use the check-cad skill. Check plate-demo/offset.stl against plate-demo/plate.json.
> Report the required and measured hole spacing. Leave both files unchanged.

Expect `failed` with **40.50 mm** measured against **40 ± 0.05 mm**.
Repeat with `nominal.stl` for `ready`. The [skill](../plugins/mesh-repair-mcp/skills/check-cad/SKILL.md)
resolves absolute paths because the plugin can serve several projects.
Use an [explicit project configuration](cad.md#use-a-local-agent) if you
need to bind relative paths to one project.

## Local test and removal

To test a checkout before publication, replace `alphadl/mesh-repair-mcp`
in the two-step marketplace commands with the absolute checkout path.
Both clients read the same [catalog](../.claude-plugin/marketplace.json)
and load one skill and one server. Verify the install with `codex mcp list`
or `claude mcp list`. If startup fails, run the demo command above in the
client's environment to check package availability and restart the client.

To remove the plugin, run the pair for your client. This keeps saved sessions.

```sh
codex plugin remove mesh-repair-mcp@alphadl-cad
codex plugin marketplace remove alphadl-cad
```

```sh
claude plugin uninstall mesh-repair-mcp@alphadl-cad
claude plugin marketplace remove alphadl-cad
```
