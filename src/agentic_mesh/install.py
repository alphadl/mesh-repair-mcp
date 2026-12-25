"""Project-only client setup. Never run commands taken from a client's config."""

from contextlib import contextmanager, nullcontext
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
MODES = ("auto", "cad", "core", "glb", "full")


def cad_entry(project, command, args, *, mode="cad"):
    """Build a project launcher. Bare stdio exposes the full, non-executing catalog."""
    if mode not in MODES:
        raise ValueError("Choose auto, cad, core, glb or full mode.")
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


def _settings(client, original):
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
    return data, section


def _edit(client, original, entry, remove, *, previous=None):
    data, section = _settings(client, original)
    toml = client == "codex"
    servers = data.setdefault(section, {})
    replacing = NAME in servers and servers[NAME] != entry
    if replacing and (previous is None or servers[NAME] != previous or remove):
        raise ValueError(
            f"Existing {NAME} settings differ. Review them manually. No changes made."
        )
    if not replacing and remove != (NAME in servers):
        return ("absent" if remove else "unchanged"), original

    if toml:
        # Require a round trip of all TOML data. Never strip unrelated comments
        # or reserialize credentials. A hand-edited block is not ours to delete.
        block = codex_block(entry)
        if replacing:
            old_block = codex_block(previous)
            # A generated block must still be byte-for-byte intact. Even an
            # inline comment may contain user intent that setup must not erase.
            if original == old_block:
                updated = block
            elif original.count("\n\n" + old_block) == 1:
                updated = original.replace("\n\n" + old_block, "\n\n" + block, 1)
            else:
                raise ValueError("The Codex block changed. Merge the upgrade manually.")
            servers[NAME] = entry
        elif remove:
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
    return ("upgraded" if replacing else "removed" if remove else "installed"), updated


def _entry_digest(entry):
    return sha256(
        json.dumps(entry, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def _receipt_path(path, client):
    return path.parent / f".{NAME}-{client}.setup.json"


def _lock_path(path, client):
    return path.parent / f".{NAME}-{client}.setup.lock"


@contextmanager
def _setup_lock(path, client):
    """Serialize cooperating installers; other editors do not honor this lock."""
    if path.is_symlink() or path.parent.is_symlink():
        raise ValueError(f"Refusing to edit a symlink at {path} or its parent")
    path.parent.mkdir(exist_ok=True)
    lock = _lock_path(path, client)
    try:
        fd = os.open(lock, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        raise ValueError(
            f"Setup is locked for {client} at {lock}. Retry after the other setup finishes. "
            "If it stopped, confirm no setup is running before removing this lock."
        ) from None
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(f"{os.getpid()}\n")
        yield
    finally:
        lock.unlink(missing_ok=True)


def _receipt(client, project, entry):
    return {
        "schema_version": 1,
        "client": client,
        "project": str(project),
        "entry_sha256": _entry_digest(entry),
    }


def _check_receipt(original, client, project, entry):
    if original is None:
        return False
    try:
        value = json.loads(original, object_pairs_hook=_object)
    except (ValueError, RecursionError):
        raise ValueError("The setup receipt is invalid. Review the configuration manually.") from None
    if value != _receipt(client, project, entry):
        raise ValueError(
            "The installed entry or its setup receipt changed. Review the configuration manually. No changes made."
        )
    return True


def _legacy_entry(client, project, entry, command):
    """Recognize only the exact 0.6.0 installer layouts, never config commands."""
    for args in (
        ["mesh-repair-mcp@0.6.0"],
        ["-m", "agentic_mesh.interfaces", "mcp"],
    ):
        for mode in ("auto", "cad", "full"):
            expected = cad_entry(project, command, args, mode=mode)
            if client == "vscode":
                expected["type"] = "stdio"
            if expected == entry:
                return True
    return False


def _backup(path, original):
    """Keep a private, exclusive copy before replacing an existing entry."""
    if _read(path) != original:
        raise ValueError("Client settings changed during setup. Retry.")
    fd, name = tempfile.mkstemp(prefix=f".{path.name}.mesh-repair-backup-", dir=path.parent)
    backup = Path(name)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(original.encode("utf-8"))
    except BaseException:
        backup.unlink(missing_ok=True)
        raise
    return backup


def _commit(path, original, updated, receipt_path, receipt_original, receipt_updated, *, backup=False):
    # Validate both files before creating a backup. _write repeats the check
    # before replacement, detecting observed edits rather than providing CAS.
    if _read(path) != original or _read(receipt_path) != receipt_original:
        raise ValueError("Client settings or their receipt changed during setup. Retry.")
    saved = _backup(path, original) if backup else None
    written = False
    try:
        if original != updated:
            _write(path, original, updated)
            written = True
        if receipt_original != receipt_updated:
            _write(receipt_path, receipt_original, receipt_updated)
    except Exception as exc:
        if written:
            try:
                _write(path, updated, original)
            except Exception as restore_error:
                recovery = f" Review the settings and backup at {saved}." if saved else " Review the client settings manually."
                raise ValueError("Setup failed and automatic rollback could not complete." + recovery) from restore_error
        if saved is not None:
            saved.unlink(missing_ok=True)
        raise exc
    return saved


def _read(path):
    if path.is_symlink() or path.parent.is_symlink():
        raise ValueError(f"Refusing to edit a symlink at {path} or its parent")
    if not path.exists():
        return None
    if not path.is_file():
        raise ValueError(f"Expected a regular file at {path}")
    return path.read_bytes().decode("utf-8")


def _write(path, original, updated):
    """Reject observed edits; atomic replacement is not compare-and-swap."""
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
    client, project, command, args, *, mode="cad", remove=False, dry_run=False,
    upgrade=False,
):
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
    with nullcontext() if dry_run else _setup_lock(path, client):
        return _configure(
            client, project, path, command, args, mode=mode, remove=remove,
            dry_run=dry_run, upgrade=upgrade,
        )


def _configure(client, project, path, command, args, *, mode, remove, dry_run, upgrade):
    from .probe import probe

    entry = cad_entry(project, command, args, mode=mode)
    if client == "vscode":
        entry["type"] = "stdio"
    original = _read(path)
    data, section = _settings(client, original)
    old_entry = data.get(section, {}).get(NAME)
    receipt_path = _receipt_path(path, client)
    receipt_original = _read(receipt_path)
    has_receipt = _check_receipt(receipt_original, client, project, old_entry)
    if upgrade and remove:
        raise ValueError("Choose upgrade or uninstall, not both.")
    previous = None
    ownership = None
    if upgrade and old_entry is not None and old_entry != entry:
        if has_receipt:
            ownership = "receipt"
        elif _legacy_entry(client, project, old_entry, command):
            ownership = "legacy_0.6.0_layout"
        else:
            raise ValueError(
                "Existing settings are not an unchanged installation recognized by setup. "
                "Use the original launcher for a 0.6.0 upgrade or merge manually. No changes made."
            )
        previous = old_entry
    status, updated = _edit(client, original, entry, remove, previous=previous)
    result = {"client": client, "mode": mode, "path": str(path), "status": status}
    if previous is not None:
        result.update(changes={"before": previous, "after": entry}, ownership=ownership)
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
    receipt_updated = None if remove else _json(_receipt(client, project, entry))
    saved = _commit(
        path, original, updated, receipt_path, receipt_original, receipt_updated,
        backup=status == "upgraded",
    )
    if saved is not None:
        result["backup_path"] = str(saved)
    return result
