"""Tools-only MCP stdio server, independent of a model vendor.

Implements legacy initialize/initialized (2024-11-05 through 2025-11-25)
plus stateless per-request metadata for revision 2026-07-28. Framing is one
UTF-8 JSON-RPC object per line, not the project's simpler JSONL envelope.
Geometry calls run in disposable subprocesses by default. This is process
isolation, not an operating-system sandbox.
"""

from __future__ import annotations

import argparse
import base64
from contextlib import redirect_stdout, suppress
import inspect
import json
import math
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile

from . import __version__
from .runtime.deadline import (
    DEADLINE_ENV,
    GROUP_ENV,
    LIVE_HINT_ENV,
    deadline_after,
    remaining,
    outstanding_live_request,
)

MAX_MESSAGE_BYTES = 8 * 1024 * 1024
LEGACY_VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
MODERN_VERSION = "2026-07-28"
SUPPORTED_VERSIONS = (MODERN_VERSION, *LEGACY_VERSIONS)
SERVER_INFO = {"name": "mesh-repair-agent", "version": __version__}
CAPABILITIES = {"tools": {"listChanged": False}}
VERSION_KEY = "io.modelcontextprotocol/protocolVersion"
CLIENT_CAPABILITIES_KEY = "io.modelcontextprotocol/clientCapabilities"
SERVER_INFO_KEY = "io.modelcontextprotocol/serverInfo"


def _json(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def _finite_json(text):
    def invalid(value):
        raise ValueError(f"Non-finite JSON number: {value}")

    return json.loads(text, parse_constant=invalid)


def _valid_id(value):
    if isinstance(value, str):
        return True
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


class ProtocolError(ValueError):
    def __init__(self, code, message, data=None):
        super().__init__(message)
        self.code, self.data = code, data


def _agent_functions():
    from .agent_tools import list_agent_tools, dispatch_agent_tool

    return list_agent_tools, dispatch_agent_tool


def _dispatch(
    request,
    *,
    workspace_root,
    blender_executable,
    allow_code_execution,
    timeout,
    live_directory=None,
):
    _, dispatch = _agent_functions()
    options = {
        "workspace_root": workspace_root,
        "blender_executable": blender_executable,
        "allow_code_execution": allow_code_execution,
    }
    # Forward a caller limit when supported, without coupling this transport to
    # the internal runner's constructor or widening arbitrary tool arguments.
    if "timeout" in inspect.signature(dispatch).parameters:
        options["timeout"] = timeout
    if (
        live_directory is not None
        and "live_directory" in inspect.signature(dispatch).parameters
    ):
        options["live_directory"] = live_directory
    with redirect_stdout(sys.stderr):
        reply = dispatch(request, **options)
    if not isinstance(reply, dict) or not isinstance(reply.get("ok"), bool):
        raise ValueError("Agent dispatcher returned an invalid envelope")
    return reply


def _signal_worker_group(process, sig):
    with suppress(ProcessLookupError):
        try:
            os.killpg(process.pid, sig)
        except PermissionError:
            # macOS can report EPERM for a group containing only a zombie.
            # Reap an exited worker, then retry in case it left descendants.
            if process.poll() is None:
                raise
            os.killpg(process.pid, sig)


def _kill_process(process):
    if os.name != "posix":
        if process.poll() is None:
            process.kill()
            process.wait()
        return
    try:
        _signal_worker_group(process, signal.SIGTERM)
        process.wait(timeout=1)
    except subprocess.TimeoutExpired:
        pass
    finally:
        # Descendants may ignore SIGTERM or outlive their group leader.
        _signal_worker_group(process, signal.SIGKILL)
        process.wait()


def _isolated_dispatch(
    request,
    *,
    workspace_root,
    blender_executable,
    allow_code_execution,
    timeout,
    live_directory=None,
):
    deadline = deadline_after(timeout)
    command = [
        sys.executable,
        "-m",
        "mesh_repair_advanced.mcp_server",
        "--tool-worker",
        "--workspace",
        str(workspace_root),
        "--timeout",
        str(timeout),
    ]
    if blender_executable:
        command += ["--blender", str(blender_executable)]
    if allow_code_execution:
        command.append("--allow-code-execution")
    if live_directory is not None:
        command += ["--live-directory", str(live_directory)]
    with (
        tempfile.TemporaryDirectory(prefix="mesh-repair-call-") as directory,
        tempfile.TemporaryFile() as stdout,
        tempfile.TemporaryFile() as stderr,
    ):
        live_hint = Path(directory) / "live-request"
        process = subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=stdout,
            stderr=stderr,
            start_new_session=os.name == "posix",
            env={
                **os.environ,
                DEADLINE_ENV: str(deadline),
                LIVE_HINT_ENV: str(live_hint),
            },
        )
        terminated = False
        try:
            process.communicate(
                _json(request).encode("utf-8"), timeout=remaining(deadline)
            )
        except subprocess.TimeoutExpired:
            terminated = True
            _kill_process(process)
            identifier = outstanding_live_request(live_hint)
            if identifier is not None:
                return {
                    "ok": False,
                    "error": {
                        "code": "live_timeout",
                        "request_id": identifier,
                        "outcome": "indeterminate",
                        "message": "Live work may have started. Query blender_live_result with the request ID.",
                        "retryable": False,
                        "next_step": "Query blender_live_result with request_id before attempting another live edit.",
                    },
                }
            return {
                "ok": False,
                "error": {
                    "code": "timeout",
                    "message": f"MCP tool worker exceeded {timeout:g} seconds and was terminated",
                    "retryable": False,
                    "next_step": "Reconnect to the same workspace and inspect session evidence and any output before deciding whether to retry. A timeout does not prove that no state was committed.",
                },
            }
        finally:
            # Reap residual descendants even if the worker returned just before
            # the outer timeout and its group leader has already exited.
            if not terminated and process.poll() is None:
                _kill_process(process)
            elif not terminated and os.name == "posix":
                _signal_worker_group(process, signal.SIGKILL)
        stderr.seek(0, os.SEEK_END)
        length = stderr.tell()
        stderr.seek(max(0, length - 8192))
        logs = stderr.read().decode("utf-8", errors="replace")
        if logs:
            print(logs, end="", file=sys.stderr)
        if process.returncode:
            return {
                "ok": False,
                "error": {
                    "code": "worker_failed",
                    "message": f"MCP tool worker exited with code {process.returncode}; no successful repair is inferred",
                },
            }
        stdout.seek(0)
        payload = stdout.read(MAX_MESSAGE_BYTES + 1)
        if len(payload) > MAX_MESSAGE_BYTES:
            return {
                "ok": False,
                "error": {
                    "code": "response_too_large",
                    "message": "Tool response exceeds 8 MiB; request bounded observations",
                },
            }
        try:
            reply = _finite_json(payload.decode("utf-8"))
            if not isinstance(reply, dict) or not isinstance(reply.get("ok"), bool):
                raise ValueError()
            return reply
        except (ValueError, UnicodeDecodeError):
            return {
                "ok": False,
                "error": {
                    "code": "worker_protocol_error",
                    "message": "Tool worker did not return a JSON envelope",
                },
            }


class MCPServer:
    def __init__(
        self,
        *,
        workspace_root,
        blender_executable=None,
        allow_code_execution=False,
        timeout=90,
        dispatcher=None,
        tool_provider=None,
        isolate_calls=True,
        live_directory=None,
    ):
        if (
            isinstance(timeout, bool)
            or not isinstance(timeout, (int, float))
            or not math.isfinite(timeout)
            or timeout <= 0
        ):
            raise ValueError("timeout must be finite and positive")
        if type(allow_code_execution) is not bool or type(isolate_calls) is not bool:
            raise ValueError("allow_code_execution and isolate_calls must be boolean")
        self.workspace_root = Path(workspace_root).expanduser().resolve()
        self.blender_executable = blender_executable
        self.live_directory = live_directory
        self.allow_code_execution = bool(allow_code_execution)
        self.timeout = float(timeout)
        self.dispatcher, self.tool_provider = dispatcher, tool_provider
        self.isolate_calls = isolate_calls
        self.legacy_version = None
        self.initialized = False

    def list_tools(self):
        """Return MCP definitions for the tools enabled on this server."""
        provider = self.tool_provider or _agent_functions()[0]
        with redirect_stdout(sys.stderr):
            # Code-generation tools may only be listed when locally enabled.
            options = {}
            if "allow_code_execution" in inspect.signature(provider).parameters:
                options["allow_code_execution"] = self.allow_code_execution
            definitions = provider(**options)
        if not isinstance(definitions, list):
            raise ValueError("Tool provider must return a list")
        tools = []
        seen = set()
        for spec in definitions:
            name = spec["name"]
            if name in seen:
                raise ValueError("Tool names must be unique")
            seen.add(name)
            tools.append(
                {
                    "name": name,
                    "description": spec.get("description", ""),
                    "inputSchema": spec["parameters"],
                }
            )
            if self.tool_provider is None:
                from .registry import family_for_tool

                tools[-1]["_meta"] = {
                    "agentic-mesh/family": family_for_tool(name).value
                }
        return tools

    def _modern_version(self, params):
        meta = params.get("_meta", {})
        if not isinstance(meta, dict):
            raise ProtocolError(-32602, "_meta must be an object")
        if VERSION_KEY not in meta:
            return None
        version = meta[VERSION_KEY]
        if not isinstance(version, str):
            raise ProtocolError(-32602, "protocolVersion metadata must be a string")
        if version != MODERN_VERSION:
            raise ProtocolError(
                -32022,
                "Unsupported protocol version",
                {"requested": version, "supported": list(SUPPORTED_VERSIONS)},
            )
        if not isinstance(meta.get(CLIENT_CAPABILITIES_KEY), dict):
            raise ProtocolError(
                -32602, "Modern requests require clientCapabilities metadata"
            )
        return version

    @staticmethod
    def _complete(result, modern):
        if modern:
            result = {
                **result,
                "resultType": "complete",
                "_meta": {SERVER_INFO_KEY: dict(SERVER_INFO)},
            }
        return result

    def _images(self, result):
        """Embed generated workspace PNGs for multimodal clients, with a budget.

        External arbitrary file paths are never opened as a consequence of a
        tool response. Only image/view records below this configured workspace.
        """
        paths = []

        def collect(value, context=False):
            if isinstance(value, dict):
                if context:
                    for key in ("path", "filepath", "image_path"):
                        if isinstance(value.get(key), str):
                            paths.append(value[key])
                for key, item in value.items():
                    if isinstance(item, (dict, list)):
                        collect(item, context or key in ("images", "views"))
            elif isinstance(value, list):
                for item in value:
                    if isinstance(item, str) and context:
                        paths.append(item)
                    elif isinstance(item, (dict, list)):
                        collect(item, context)

        collect(result)
        items = []
        total = 0
        seen = set()
        for value in paths:
            if len(items) >= 6:
                break
            try:
                path = Path(value).expanduser().resolve()
                if (
                    path in seen
                    or self.workspace_root not in path.parents
                    or path.suffix.lower() not in (".png", ".jpg", ".jpeg")
                ):
                    continue
                seen.add(path)
                if not path.is_file():
                    continue
                size = path.stat().st_size
                if size > 4 * 1024 * 1024 or total + size > 6 * 1024 * 1024:
                    continue
                with path.open("rb") as stream:
                    raw = stream.read(min(4 * 1024 * 1024, 6 * 1024 * 1024 - total) + 1)
                if len(raw) != size:
                    continue
            except (OSError, RuntimeError):
                continue
            if not (
                raw.startswith(b"\x89PNG\r\n\x1a\n") or raw.startswith(b"\xff\xd8")
            ):
                continue
            mime = "image/png" if raw.startswith(b"\x89PNG\r\n\x1a\n") else "image/jpeg"
            items.append(
                {
                    "type": "image",
                    "data": base64.b64encode(raw).decode("ascii"),
                    "mimeType": mime,
                }
            )
            total += size
        return items

    def call_tool(self, params, version):
        """Dispatch a validated tools/call request and build its MCP result."""
        if set(params) - {"name", "arguments", "_meta"}:
            raise ProtocolError(-32602, "Unknown tools/call parameters")
        name = params.get("name")
        arguments = params.get("arguments", {})
        if not isinstance(name, str) or not isinstance(arguments, dict):
            raise ProtocolError(
                -32602, "tools/call requires a name and object arguments"
            )
        if name not in {tool["name"] for tool in self.list_tools()}:
            raise ProtocolError(-32602, f"Unknown tool: {name}")
        request = {"name": name, "arguments": arguments}
        if self.dispatcher:
            with redirect_stdout(sys.stderr):
                reply = self.dispatcher(request)
        elif self.isolate_calls:
            reply = _isolated_dispatch(
                request,
                workspace_root=self.workspace_root,
                blender_executable=self.blender_executable,
                allow_code_execution=self.allow_code_execution,
                timeout=self.timeout,
                live_directory=self.live_directory,
            )
        else:
            reply = _dispatch(
                request,
                workspace_root=self.workspace_root,
                blender_executable=self.blender_executable,
                allow_code_execution=self.allow_code_execution,
                timeout=self.timeout,
                live_directory=self.live_directory,
            )
        if not isinstance(reply, dict) or not isinstance(reply.get("ok"), bool):
            raise ProtocolError(-32603, "Tool dispatcher returned an invalid envelope")
        data = (
            reply.get("result", {})
            if reply["ok"]
            else {
                "error": reply.get(
                    "error", {"code": "execution_error", "message": "Tool failed"}
                )
            }
        )
        if not isinstance(data, dict):
            data = {"value": data}
        result = {
            "content": [{"type": "text", "text": _json(data)}],
            "isError": not reply["ok"],
        }
        if version not in ("2024-11-05", "2025-03-26"):
            result["structuredContent"] = data
        if reply["ok"]:
            result["content"] += self._images(data)
        return result

    # Compatibility for embeddings written against the previous transport.
    _tools = list_tools
    _call = call_tool

    def handle(self, message):
        request_id = None
        notification = False
        try:
            if (
                not isinstance(message, dict)
                or message.get("jsonrpc") != "2.0"
                or not isinstance(message.get("method"), str)
            ):
                raise ProtocolError(-32600, "Invalid JSON-RPC request")
            notification = "id" not in message
            request_id = message.get("id")
            if not notification and not _valid_id(request_id):
                request_id = None
                raise ProtocolError(-32600, "Invalid JSON-RPC request id")
            params = message.get("params", {})
            if not isinstance(params, dict):
                raise ProtocolError(-32602, "params must be an object")
            method = message["method"]
            if notification:
                if method == "notifications/initialized" and self.legacy_version:
                    self.initialized = True
                # Notifications (including cancellation) never receive responses.
                return None
            modern = self._modern_version(params)
            if method == "initialize":
                if modern:
                    raise ProtocolError(
                        -32601,
                        "Modern MCP does not use initialize; call server/discover",
                    )
                if self.legacy_version:
                    raise ProtocolError(-32600, "Connection is already initialized")
                if (
                    not isinstance(params.get("protocolVersion"), str)
                    or not isinstance(params.get("capabilities"), dict)
                    or not isinstance(params.get("clientInfo"), dict)
                    or not isinstance(params["clientInfo"].get("name"), str)
                    or not isinstance(params["clientInfo"].get("version"), str)
                ):
                    raise ProtocolError(
                        -32602,
                        "initialize requires protocolVersion, capabilities and clientInfo",
                    )
                requested = params["protocolVersion"]
                self.legacy_version = (
                    requested if requested in LEGACY_VERSIONS else LEGACY_VERSIONS[0]
                )
                result = {
                    "protocolVersion": self.legacy_version,
                    "capabilities": CAPABILITIES,
                    "serverInfo": SERVER_INFO,
                    "instructions": "Inspect capabilities and task constraints before repair. needs_review is not certified success. Original assets are retained.",
                }
            elif method == "ping":
                result = {}
            else:
                if not modern and not (self.legacy_version and self.initialized):
                    raise ProtocolError(
                        -32002,
                        "Initialize the legacy connection or supply modern request metadata",
                    )
                if method == "server/discover":
                    if not modern:
                        raise ProtocolError(
                            -32601, "server/discover requires modern request metadata"
                        )
                    result = {
                        "supportedVersions": list(SUPPORTED_VERSIONS),
                        "capabilities": CAPABILITIES,
                        "ttlMs": 300000,
                        "cacheScope": "private",
                    }
                elif method == "tools/list":
                    if set(params) - {"cursor", "_meta"}:
                        raise ProtocolError(-32602, "Unknown tools/list parameters")
                    if params.get("cursor") not in (None, ""):
                        raise ProtocolError(-32602, "Invalid pagination cursor")
                    result = {"tools": self.list_tools()}
                    if modern:
                        result.update(ttlMs=300000, cacheScope="private")
                elif method == "tools/call":
                    result = self.call_tool(params, modern or self.legacy_version)
                else:
                    raise ProtocolError(-32601, f"Method not found: {method}")
            return {
                "jsonrpc": "2.0",
                "id": request_id,
                "result": self._complete(result, modern),
            }
        except ProtocolError as exc:
            if notification:
                return None
            error = {"code": exc.code, "message": str(exc)}
            if exc.data is not None:
                error["data"] = exc.data
            return {"jsonrpc": "2.0", "id": request_id, "error": error}
        except Exception as exc:
            if notification:
                return None
            print(f"MCP internal error: {type(exc).__name__}", file=sys.stderr)
            return {
                "jsonrpc": "2.0",
                "id": request_id,
                "error": {"code": -32603, "message": "Internal tool server error"},
            }

    def serve(self, input_stream=None, output_stream=None):
        input_stream = input_stream or sys.stdin.buffer
        output_stream = output_stream or sys.stdout
        while True:
            line = input_stream.readline(MAX_MESSAGE_BYTES + 1)
            if not line:
                return 0
            if isinstance(line, str):
                raw = line.encode("utf-8")
            else:
                raw = line
            if len(raw) > MAX_MESSAGE_BYTES:
                reply = {
                    "jsonrpc": "2.0",
                    "id": None,
                    "error": {"code": -32700, "message": "Message exceeds 8 MiB"},
                }
                output_stream.write(_json(reply) + "\n")
                output_stream.flush()
                return 2
            if not raw.strip():
                continue
            try:
                message = _finite_json(raw.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                reply = {
                    "jsonrpc": "2.0",
                    "id": None,
                    "error": {"code": -32700, "message": "Invalid UTF-8 JSON"},
                }
            else:
                reply = self.handle(message)
            if reply is not None:
                output_stream.write(_json(reply) + "\n")
                output_stream.flush()


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Mesh repair MCP stdio server (legacy and modern protocol versions)"
    )
    parser.add_argument("--workspace", required=True)
    parser.add_argument("--blender")
    parser.add_argument(
        "--live-directory", help="Use an explicitly installed local Blender live bridge"
    )
    parser.add_argument("--timeout", type=float, default=90)
    parser.add_argument(
        "--allow-code-execution",
        action="store_true",
        help="Expose trusted local modeling-code execution; this is not an OS sandbox",
    )
    parser.add_argument("--tool-worker", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    # Unwind active runner finally blocks when an MCP client terminates the
    # server or an outer worker timeout sends SIGTERM. A default abrupt exit
    # could otherwise leave a nested headless Blender process behind.
    def terminate(signum, _frame):
        raise SystemExit(128 + signum)

    try:
        signal.signal(signal.SIGTERM, terminate)
    except ValueError:
        pass  # An embedding host may call main off its main thread.
    if not math.isfinite(args.timeout) or args.timeout <= 0:
        parser.error("--timeout must be finite and positive")
    if args.tool_worker:
        if os.name == "posix" and os.getpgrp() == os.getpid():
            os.environ[GROUP_ENV] = str(os.getpgrp())
        raw = sys.stdin.buffer.read(MAX_MESSAGE_BYTES + 1)
        try:
            if len(raw) > MAX_MESSAGE_BYTES:
                raise ValueError("Request exceeds 8 MiB")
            request = _finite_json(raw.decode("utf-8"))
            result = _dispatch(
                request,
                workspace_root=args.workspace,
                blender_executable=args.blender,
                allow_code_execution=args.allow_code_execution,
                timeout=args.timeout,
                live_directory=args.live_directory,
            )
        except Exception as exc:
            result = {
                "ok": False,
                "error": {"code": "worker_error", "message": str(exc)},
            }
        # Workers use a binary pipe. The parent decodes UTF-8, even on a
        # Windows host where redirected Python stdout defaults to cp1252.
        sys.stdout.buffer.write((_json(result) + "\n").encode("utf-8"))
        return 0
    return MCPServer(
        workspace_root=args.workspace,
        blender_executable=args.blender,
        allow_code_execution=args.allow_code_execution,
        timeout=args.timeout,
        live_directory=args.live_directory,
    ).serve()


if __name__ == "__main__":
    raise SystemExit(main())
