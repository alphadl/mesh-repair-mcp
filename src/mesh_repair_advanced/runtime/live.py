"""Opt-in local filequeue bridge for the current Blender scene.

Run install_live_bridge(directory) explicitly inside Blender. The bridge exposes
fixed commands, not arbitrary Python. Directory mode 0700 and a local random
capability token delimit this channel; it is not a multi-user network service.
"""

from __future__ import annotations
import hmac
import json
import math
import os
from pathlib import Path
import re
import secrets
import tempfile
import time
import uuid

from .deadline import (
    deadline_after,
    remaining,
    record_live_request,
    forget_live_request,
)
from .runner import _failure

LIVE_COMMANDS = {
    "scene_info",
    "audit_attributes",
    "snapshot",
    "apply_candidate",
    "observe",
    "observe_mesh",
    "workspace_call",
    "inspect_interactions",
    "combine_objects",
    "transfer_attributes",
}
_BRIDGES = {}
_ID = re.compile(r"^[a-f0-9]{32}$")


def _write_exclusive(path, payload):
    encoded = json.dumps(payload, allow_nan=False).encode("utf-8")
    fd, name = tempfile.mkstemp(prefix=".queue-", dir=path.parent)
    temporary = Path(name)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(encoded)
        os.link(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _config(directory):
    path = directory / "bridge.json"
    if not path.is_file():
        raise ValueError("Live bridge is not installed in this directory")
    if path.stat().st_size > 65536:
        raise ValueError("Invalid live bridge configuration")
    value = json.loads(path.read_text(encoding="utf-8"))
    if (
        not isinstance(value, dict)
        or value.get("status") != "running"
        or not isinstance(value.get("token"), str)
    ):
        raise ValueError("Live bridge is not running")
    return value


class LiveBlenderClient:
    def __init__(self, directory, timeout=90):
        if (
            isinstance(timeout, bool)
            or not isinstance(timeout, (int, float))
            or not math.isfinite(timeout)
            or timeout <= 0
        ):
            raise ValueError("timeout must be finite and positive")
        self.directory = Path(directory).expanduser().resolve()
        self.timeout = float(timeout)

    def call(self, command, arguments=None, *, deadline=None):
        limit = deadline_after(self.timeout)
        deadline = limit if deadline is None else min(deadline, limit)
        if not remaining(deadline):
            return _failure(
                "timeout", "The request deadline expired before queueing a live action"
            )
        if not isinstance(command, str) or command not in LIVE_COMMANDS:
            return _failure(
                "live_command_disabled",
                "This command is not available in the live bridge",
            )
        if arguments is None:
            arguments = {}
        if not isinstance(arguments, dict):
            return _failure("invalid_arguments", "arguments must be an object")
        try:
            config = _config(self.directory)
            identifier = uuid.uuid4().hex
            payload = {
                "id": identifier,
                "command": command,
                "arguments": arguments,
                "token": config["token"],
                "expires_unix": time.time() + remaining(deadline),
            }
            if len(json.dumps(payload, allow_nan=False).encode()) > 1024 * 1024:
                raise ValueError("Request exceeds 1 MiB")
            request = self.directory / "inbox" / f"{identifier}.json"
            record_live_request(identifier)
            _write_exclusive(request, payload)
        except Exception as exc:
            return _failure("live_bridge_unavailable", exc)
        response = self.directory / "outbox" / f"{identifier}.json"
        try:
            while time.monotonic() < deadline:
                if response.is_file():
                    result = self.result(identifier)
                    forget_live_request()
                    return result
                time.sleep(min(0.05, remaining(deadline)))
        except BaseException:
            # A terminating outer worker should cancel a still-queued action.
            # A processing request cannot be cancelled; its expiry only governs
            # whether execution may start, not interruption of native work.
            request.unlink(missing_ok=True)
            raise
        # Pending requests can be cancelled. In-flight native/UI work cannot be
        # killed without killing Blender: report uncertainty and retain its ID.
        cancelled = False
        try:
            request.unlink()
            cancelled = True
        except FileNotFoundError:
            pass
        return _failure(
            "live_timeout",
            "Live Blender did not respond before the deadline; in-flight work may still finish",
            request_id=identifier,
            pending_request_cancelled=cancelled,
            outcome="cancelled_before_execution" if cancelled else "indeterminate",
            response_path=str(response),
        )

    def result(self, request_id):
        if not isinstance(request_id, str) or not _ID.fullmatch(request_id):
            return _failure("invalid_request_id", "Invalid live request ID")
        response = self.directory / "outbox" / f"{request_id}.json"
        if not response.is_file():
            return _failure(
                "live_result_pending", "No completed result yet", request_id=request_id
            )
        try:
            if response.stat().st_size > 8 * 1024 * 1024:
                raise ValueError("Live response exceeds 8 MiB")
            value = json.loads(response.read_text(encoding="utf-8"))
            if not isinstance(value, dict) or type(value.get("ok")) is not bool:
                raise ValueError("Malformed live response")
            value["runtime"] = {"mode": "live", "request_id": request_id}
            # Keep completed responses for idempotent recovery after timeouts.
            return value
        except Exception as exc:
            return _failure("live_protocol_error", exc, request_id=request_id)


def install_live_bridge(directory, *, interval=0.1):
    """Explicitly register a fixed-command timer on Blender's main thread.

    Does not install a system addon or change Blender preferences. stop_live_bridge
    unregisters it; reusing a directory from a previous process needs an explicit
    cleanup of that directory's old bridge.json (not done automatically).
    """
    import bpy

    if (
        isinstance(interval, bool)
        or not isinstance(interval, (int, float))
        or not math.isfinite(interval)
        or not 0.05 <= interval <= 10
    ):
        raise ValueError("interval must be between .05 and 10 seconds")
    root = Path(directory).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    if os.name != "nt":
        os.chmod(root, 0o700)
    if str(root) in _BRIDGES:
        raise ValueError("A live bridge is already running in this directory")
    for name in ("inbox", "processing", "outbox"):
        (root / name).mkdir(exist_ok=True, mode=0o700)
        if os.name != "nt":
            os.chmod(root / name, 0o700)
    config = {
        "schema_version": "1.0",
        "status": "running",
        "token": secrets.token_hex(32),
        "pid": os.getpid(),
    }
    _write_exclusive(root / "bridge.json", config)
    try:
        os.chmod(root / "bridge.json", 0o600)
    except OSError:
        pass

    def tick():
        from .worker import execute_command

        for path in sorted((root / "inbox").glob("*.json"))[:4]:
            if not _ID.fullmatch(path.stem) or path.is_symlink():
                continue
            response = root / "outbox" / path.name
            processing = root / "processing" / path.name
            if response.exists():
                path.unlink(missing_ok=True)
                continue
            try:
                if path.stat().st_size > 1024 * 1024:
                    raise ValueError("Request exceeds 1 MiB")
                request = json.loads(path.read_text(encoding="utf-8"))
                if not isinstance(request, dict) or set(request) != {
                    "id",
                    "command",
                    "arguments",
                    "token",
                    "expires_unix",
                }:
                    raise ValueError("Malformed live request")
                if request["id"] != path.stem:
                    raise ValueError("Request ID does not match filename")
                if not isinstance(request["token"], str) or not hmac.compare_digest(
                    request["token"], config["token"]
                ):
                    raise ValueError("Invalid live capability token")
                expiry = request["expires_unix"]
                if (
                    isinstance(expiry, bool)
                    or not isinstance(expiry, (int, float))
                    or not math.isfinite(expiry)
                ):
                    raise ValueError("Live request expiry must be finite")
                if expiry <= time.time():
                    raise TimeoutError(
                        "Live request expired before execution; no action was performed"
                    )
                if request["command"] not in LIVE_COMMANDS:
                    raise ValueError("Live command disabled")
                if not isinstance(request["arguments"], dict):
                    raise ValueError("arguments must be an object")
                path.rename(processing)
                result = execute_command(
                    request["command"], request["arguments"], live=True
                )
            except Exception as exc:
                result = _failure(
                    "live_request_expired"
                    if isinstance(exc, TimeoutError)
                    else "live_request_error",
                    exc,
                )
            try:
                _write_exclusive(response, result)
            except FileExistsError:
                pass
            finally:
                path.unlink(missing_ok=True)
                processing.unlink(missing_ok=True)
        return float(interval)

    _BRIDGES[str(root)] = {"tick": tick, "config": config}
    try:
        bpy.app.timers.register(tick, first_interval=float(interval), persistent=True)
    except Exception:
        _BRIDGES.pop(str(root), None)
        (root / "bridge.json").unlink(missing_ok=True)
        raise
    # Do not expose the bearer token in normal command/tool output.
    return {
        "directory": str(root),
        "status": "running",
        "commands": sorted(LIVE_COMMANDS),
    }


def stop_live_bridge(directory):
    import bpy

    root = Path(directory).expanduser().resolve()
    bridge = _BRIDGES.pop(str(root), None)
    if bridge is None:
        return {"directory": str(root), "status": "not_registered_in_this_process"}
    if bpy.app.timers.is_registered(bridge["tick"]):
        bpy.app.timers.unregister(bridge["tick"])
    config = dict(bridge["config"])
    config["status"] = "stopped"
    # Same process owns this config; preserve token and leave audit files intact.
    (root / "bridge.json").write_text(json.dumps(config), encoding="utf-8")
    return {"directory": str(root), "status": "stopped"}
