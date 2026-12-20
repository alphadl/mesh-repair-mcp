"""Exercise an installer-built CAD launcher over the stdio wire."""

import json
import math
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from .advanced import CAD_TOOLS
from .plate_demo import CONTRACT, plate, write_stl


def _requests(path):
    messages = [
        {
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "mesh-repair-probe", "version": "1"},
            },
        },
        {"method": "notifications/initialized"},
        {"id": 2, "method": "tools/list"},
        {
            "id": 3,
            "method": "tools/call",
            "params": {
                "name": "mesh_check",
                "arguments": {"input_path": str(path), "acceptance": CONTRACT},
            },
        },
    ]
    return "".join(json.dumps({"jsonrpc": "2.0", **m}) + "\n" for m in messages)


def _summary(stdout):
    try:
        replies = [json.loads(line) for line in stdout.splitlines()]
        if [r["id"] for r in replies] != [1, 2, 3] or any(
            r["jsonrpc"] != "2.0" or "error" in r for r in replies
        ):
            raise ValueError
        init, catalog, check = [r["result"] for r in replies]
        server = init["serverInfo"]
        if (
            init["protocolVersion"] != "2025-06-18"
            or server["name"] != "mesh-repair-mcp"
            or not isinstance(server["version"], str)
            or not server["version"]
        ):
            raise ValueError
        tools = sorted(item["name"] for item in catalog["tools"])
    except (ValueError, TypeError, KeyError, RecursionError) as exc:
        raise ValueError(
            "Invalid MCP response. Check the server version and launcher."
        ) from exc
    if tools != sorted(CAD_TOOLS):
        raise ValueError("Expected four CAD tools. Check that --cad is enabled.")
    try:
        report = check["structuredContent"]
        holes = report["checks"]["holes"]
        spacing = holes["measured_spacing"]
        if (
            check["isError"] is not False
            or report["status"] != "failed"
            or report["failed_checks"] != ["holes"]
            or holes["spacing_status"] != "fail"
            or not math.isclose(spacing, 40.5, abs_tol=1e-5)
        ):
            raise ValueError
    except (ValueError, TypeError, KeyError, OverflowError) as exc:
        raise ValueError("mesh_check did not detect the 40.5 mm hole spacing.") from exc
    return {
        "server": server["name"],
        "version": server["version"],
        "tools": tools,
        "measured_spacing": round(spacing, 5),
    }


def probe(command: str, args: list[str], *, timeout: float = 60) -> dict:
    """Probe only a trusted launcher generated here, never a client's saved command."""
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("The MCP probe timeout must be finite and positive.")
    try:
        with TemporaryDirectory(prefix="mesh-repair-probe-") as scratch:
            root = Path(scratch).resolve()
            path = root / "offset.stl"
            write_stl(path, plate(dx=0.5))
            argv = [command]
            options = iter(args)
            for arg in options:
                if arg == "--workspace":
                    next(options, None)
                elif not arg.startswith("--workspace="):
                    argv.append(arg)
            argv.extend(["--workspace", str(root / "workspace")])
            process = subprocess.run(
                argv,
                cwd=root,
                input=_requests(path),
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
            )
    except subprocess.TimeoutExpired as exc:
        raise ValueError(
            "MCP probe timed out. Check package availability and retry."
        ) from exc
    except OSError as exc:
        raise ValueError(f"Cannot launch the MCP probe. {exc}") from exc
    if process.returncode:
        # Package manager errors can contain private index URLs and credentials.
        error = process.stderr.lower()
        hint = "Check the launcher, package and project directory."
        if "not permitted" in error or "denied" in error:
            hint = "Check access to the project, temporary folder and launcher cache."
        elif "failed to fetch" in error or "failed to download" in error:
            hint = "Check network access to the Python package index and retry."
        elif "no module named" in error:
            hint = "Reinstall mesh-repair-mcp in the launcher's Python environment."
        raise ValueError(f"MCP server exited with code {process.returncode}. {hint}")
    return _summary(process.stdout)
