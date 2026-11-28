"""Isolated Blender jobs and an opt-in fixed-command live-scene channel.

A child process protects the host from native failures, not from filesystem or
network access by trusted Python scripts. No claim of an OS sandbox is made.
"""

from __future__ import annotations
import json
import math
import os
from pathlib import Path
import shutil
import signal
import subprocess
import tempfile
import time

from .deadline import DEADLINE_ENV, deadline_after, remaining, shared_worker_group

COMMANDS = (
    "scene_info",
    "audit_attributes",
    "snapshot",
    "apply_candidate",
    "observe",
    "observe_mesh",
    "import_asset",
    "build_from_code",
    "workspace_call",
    "inspect_interactions",
    "combine_objects",
    "transfer_attributes",
)


def _failure(code, message, **details):
    return {"ok": False, "error": {"code": code, "message": str(message), **details}}


def _terminate(process, shared_group=False):
    if process is None or process.poll() is not None:
        return
    if os.name == "posix" and not shared_group:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    else:
        process.kill()
    process.wait(timeout=5)


def resolve_blender_executable(executable=None):
    """Find Blender and follow launcher symlinks to its bundled resources."""
    if executable is None:
        executable = shutil.which("blender")
        if executable is None:
            app = Path("/Applications/Blender.app/Contents/MacOS/Blender")
            return str(app.resolve()) if app.is_file() else None
    elif os.path.basename(executable) == os.fspath(executable):
        executable = shutil.which(executable) or executable
    return str(Path(executable).expanduser().resolve()) if executable else None


class BlenderRunner:
    def __init__(
        self,
        executable=None,
        timeout=90,
        *,
        allow_code_execution=False,
        live_directory=None,
    ):
        if (
            isinstance(timeout, bool)
            or not isinstance(timeout, (int, float))
            or not math.isfinite(timeout)
            or timeout <= 0
        ):
            raise ValueError("timeout must be a finite positive number")
        if type(allow_code_execution) is not bool:
            raise ValueError("allow_code_execution must be boolean")
        self.timeout = float(timeout)
        self.allow_code_execution = allow_code_execution
        self.live_directory = (
            Path(live_directory).expanduser().resolve() if live_directory else None
        )
        self.executable = resolve_blender_executable(executable)

    def call(self, command, arguments=None):
        deadline = deadline_after(self.timeout)
        if not remaining(deadline):
            return _failure(
                "timeout", "The request deadline expired before starting Blender"
            )
        if command not in COMMANDS:
            return _failure("invalid_command", "Unknown Blender command")
        if arguments is None:
            arguments = {}
        if not isinstance(arguments, dict):
            return _failure("invalid_arguments", "arguments must be an object")
        try:
            encoded = json.dumps(
                {
                    "command": command,
                    "arguments": arguments,
                    "allow_code_execution": self.allow_code_execution,
                },
                allow_nan=False,
            )
        except (ValueError, TypeError):
            return _failure(
                "invalid_arguments", "arguments must contain finite JSON values"
            )
        if len(encoded.encode()) > 1024 * 1024:
            return _failure("request_too_large", "Blender request exceeds 1 MiB")
        if command == "build_from_code" and not self.allow_code_execution:
            return _failure(
                "code_execution_disabled",
                "Trusted source-code execution requires BlenderRunner(allow_code_execution=True)",
            )
        if self.live_directory is not None:
            from .live import LiveBlenderClient

            client = LiveBlenderClient(self.live_directory, timeout=self.timeout)
            return client.call(command, arguments, deadline=deadline)
        if self.executable is None or not Path(self.executable).is_file():
            return _failure(
                "blender_unavailable",
                "Provide a Blender executable, or configure the live Blender bridge",
            )
        started = time.monotonic()
        with tempfile.TemporaryDirectory(prefix="mesh-repair-blender-") as directory:
            root = Path(directory)
            request = root / "request.json"
            response = root / "response.json"
            request.write_text(encoded, encoding="utf-8")
            worker = Path(__file__).with_name("worker.py")
            # Disable embedded .blend Python; supplied worker/script is explicit.
            args = [
                self.executable,
                "--background",
                "--factory-startup",
                "--disable-autoexec",
                "--python-exit-code",
                "1",
                "--python",
                str(worker),
                "--",
                str(request),
                str(response),
            ]
            with (root / "worker.log").open("wb") as log:
                process = None
                shared_group = shared_worker_group()
                try:
                    process = subprocess.Popen(
                        args,
                        stdout=log,
                        stderr=subprocess.STDOUT,
                        start_new_session=(os.name == "posix" and not shared_group),
                        env={**os.environ, DEADLINE_ENV: str(deadline)},
                    )
                    try:
                        process.wait(timeout=remaining(deadline))
                    except subprocess.TimeoutExpired:
                        _terminate(process, shared_group)
                        return _failure(
                            "timeout",
                            "Blender worker reached the request deadline and was terminated",
                            outcome="no_success_inferred",
                        )
                except OSError as exc:
                    return _failure("blender_unavailable", exc)
                finally:
                    # In an isolated MCP call the outer supervisor owns the
                    # entire process group. A standalone runner owns its own.
                    _terminate(process, shared_group)
            with (root / "worker.log").open("rb") as log:
                log.seek(0, os.SEEK_END)
                log.seek(max(0, log.tell() - 8192))
                logs = log.read().decode("utf-8", errors="replace")
            if process.returncode != 0:
                return _failure(
                    "worker_failed",
                    f"Blender exited with code {process.returncode}",
                    worker_log=logs,
                )
            if not response.is_file():
                return _failure(
                    "worker_protocol_error",
                    "Blender returned no JSON result",
                    worker_log=logs,
                )
            if response.stat().st_size > 8 * 1024 * 1024:
                return _failure(
                    "worker_protocol_error", "Blender response exceeds 8 MiB"
                )
            try:
                result = json.loads(response.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                return _failure("worker_protocol_error", exc, worker_log=logs)
            if not isinstance(result, dict) or type(result.get("ok")) is not bool:
                return _failure("worker_protocol_error", "Invalid response envelope")
            result["runtime"] = {
                "mode": "headless",
                "elapsed_seconds": round(time.monotonic() - started, 3),
                "executable": self.executable,
            }
            if not result["ok"]:
                result["error"]["worker_log"] = logs
            return result
