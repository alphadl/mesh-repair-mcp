"""Project-only client setup. Never run commands taken from a client's config."""

from hashlib import sha256
import json
import os
from pathlib import Path
import tempfile

CLIENTS = {
    "codex": ".codex/config.toml",
    "claude": ".mcp.json",
    "cursor": ".cursor/mcp.json",
    "vscode": ".vscode/mcp.json",
}
NAME = "mesh-repair-mcp"
MODES = ("auto", "cad", "core", "full")


def cad_entry(project, command, args, *, mode="cad"):
    """Build a project launcher. Bare stdio exposes the full, non-executing catalog."""
    if mode not in MODES:
        raise ValueError("Choose auto, cad, core or full mode.")
    # A stable Python launcher should not import modules from a client's cwd.
    if args and args[0] == "-m":
        args = ["-I", *args]
    if mode != "full":
        args = [*args, f"--{mode}", "--project-dir", str(project)]
    key = sha256(os.fsencode(os.path.normcase(str(project)))).hexdigest()[:20]
    workspace = Path.home() / ".mesh-repair-workspace" / key
    return {
        "command": command,
        "args": [*args, "--workspace", str(workspace)],
    }


def codex_block(entry):
    def encode(value):
        return json.dumps(value, ensure_ascii=False).replace(chr(127), "\\u007f")

    lines = [
        f"[mcp_servers.{NAME}]",
        "command = " + encode(entry["command"]),
        "args = " + encode(entry["args"]),
    ]
    if "env" in entry:
        lines.extend(["", f"[mcp_servers.{NAME}.env]"])
        lines.extend(f"{key} = {encode(val)}" for key, val in entry["env"].items())
    return "\n".join(lines) + "\n"


def _read_toml(text):
    try:
        import tomllib
    except ImportError:  # Python 3.10
        import tomli as tomllib

    try:
        return tomllib.loads(text)
    except ValueError:
        raise ValueError(
            "Cannot safely edit this TOML. Merge the mcp-config output manually."
        ) from None


def _object(pairs):
    # Duplicate keys have no reliable meaning across clients.
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate JSON keys")
    return obj


def _json(data):
    return json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2) + "\n"


def _edit(client, original, entry, remove):
    toml = client == "codex"
    section = {"codex": "mcp_servers", "vscode": "servers"}.get(client, "mcpServers")
    if original is None:
        data = {}
    elif toml:
        data = _read_toml(original)
    else:
        try:
            data = json.loads(original, object_pairs_hook=_object)
        except (ValueError, RecursionError):
            raise ValueError(
                "Expected strict JSON without comments, trailing commas or duplicate keys. Merge mcp-config manually."
            ) from None
    if not isinstance(data, dict) or not isinstance(data.get(section, {}), dict):
        raise ValueError(f"Expected a configuration object with a {section} object")
    servers = data.setdefault(section, {})
    if NAME in servers and servers[NAME] != entry:
        raise ValueError(
            f"Existing {NAME} settings differ. Review them manually. No changes made."
        )
    if remove != (NAME in servers):
        return ("absent" if remove else "unchanged"), original

    if toml:
        # Require a round trip of all TOML data. Never strip unrelated comments
        # or reserialize credentials. A hand-edited block is not ours to delete.
        block = codex_block(entry)
        if remove:
            if original == block:
                return "removed", None
            if original.count("\n\n" + block) != 1:
                raise ValueError("The Codex block changed. Remove it manually.")
            updated = original.replace("\n\n" + block, "", 1)
            del servers[NAME]
            if not servers and section not in _read_toml(updated):
                del data[section]
        else:
            updated = original + "\n\n" + block if original is not None else block
            servers[NAME] = entry
        if _read_toml(updated) != data:
            raise ValueError(
                "Cannot preserve your other Codex settings. Merge manually."
            )
    elif remove:
        if original == _json({section: {NAME: entry}}):
            return "removed", None
        del servers[NAME]
        updated = _json(data)
    else:
        servers[NAME] = entry
        updated = _json(data)
    return ("removed" if remove else "installed"), updated


def _read(path):
    if path.is_symlink() or path.parent.is_symlink():
        raise ValueError(f"Refusing to edit a symlink at {path} or its parent")
    if not path.exists():
        return None
    if not path.is_file():
        raise ValueError(f"Expected a regular file at {path}")
    return path.read_bytes().decode("utf-8")


def _write(path, original, updated):
    if _read(path) != original:
        raise ValueError("Client settings changed during setup. Retry.")
    if updated is None:
        path.unlink()
        return
    path.parent.mkdir(exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent)
    tmp = Path(name)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(updated.encode("utf-8"))
        if _read(path) != original:
            raise ValueError("Client settings changed during setup. Retry.")
        if original is None:
            # Don't overwrite a config created concurrently.
            os.link(tmp, path)
        else:
            os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def configure(
    client, project, command, args, *, mode="cad", remove=False, dry_run=False
):
    from .probe import probe

    project = Path(project).expanduser().resolve(strict=True)
    if not project.is_dir():
        raise ValueError("Choose an existing project folder.")
    path = project / CLIENTS[client]
    if project == Path.home().resolve() or (
        client == "codex"
        and "CODEX_HOME" in os.environ
        and path.parent.resolve()
        == Path(os.environ["CODEX_HOME"]).expanduser().resolve()
    ):
        raise ValueError(
            "Choose a CAD project directory outside your client settings. Use --project-dir."
        )
    entry = cad_entry(project, command, args, mode=mode)
    if client == "vscode":
        entry["type"] = "stdio"
    original = _read(path)
    status, updated = _edit(client, original, entry, remove)
    result = {"client": client, "mode": mode, "path": str(path), "status": status}
    if dry_run:
        return {**result, "status": "preview", "planned": status, "entry": entry}
    if not remove:
        result["probe"] = probe(entry["command"], entry["args"], mode=mode)
        result["next_step"] = {
            "codex": "Open this project in Codex. Check /mcp after trusting the project.",
            "claude": "Open Claude Code here. Review and approve the project server, then check /mcp.",
            "cursor": "Open this folder in Cursor and enable mesh-repair-mcp under Tools & MCP.",
            "vscode": "Open this folder in VS Code. Use MCP: List Servers to review and start mesh-repair-mcp.",
        }[client]
    if original != updated:
        _write(path, original, updated)
    return result
