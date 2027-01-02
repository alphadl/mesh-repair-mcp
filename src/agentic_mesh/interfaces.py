"""Command line, tool discovery, and an MCP stdio adapter over the same workspace."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from inspect import Parameter, signature
import json
import os
from pathlib import Path
import shutil
import sqlite3
import sys
from typing import Any, Callable, Literal, get_args, get_origin, get_type_hints

from . import __version__, advanced
from mesh_repair_advanced.mcp_server import ProtocolError
from .install import CLIENTS, MODES, cad_entry, codex_block, configure
from .io import load_mesh, save_mesh
from .workspace import Workspace


def mesh_open(ws: Workspace, path: str) -> dict:
    """Start a preview session for a local triangle file. Use its ID with mesh_inspect and mesh_propose. For a read-only file check use mesh_check."""
    return ws.inspect(ws.open(load_mesh(path)))


def mesh_inspect(ws: Workspace, session_id: str) -> dict:
    """Read diagnostics and version for a mesh_open preview ID. For advanced IDs use mesh_session_inspect, for files use mesh_file_inspect."""
    return ws.inspect(session_id)


def mesh_propose(
    ws: Workspace,
    session_id: str,
    action: Literal["compact", "clean", "orient"],
    expected_version: int | None = None,
) -> dict:
    """Preview an operation against the inspected revision. Pass expected_version to detect a stale inspection."""
    return ws.propose(session_id, action, expected_version=expected_version)


def mesh_accept(ws: Workspace, session_id: str, candidate_id: str) -> dict:
    """Commit an admissible candidate if the session still matches its base version."""
    return ws.accept(session_id, candidate_id)


def mesh_reject(ws: Workspace, session_id: str, candidate_id: str) -> dict:
    """Discard a pending candidate and keep the current triangles."""
    return ws.reject(session_id, candidate_id)


def mesh_undo(ws: Workspace, session_id: str, expected_version: int) -> dict:
    """Restore the previous geometry if the inspected version is still current."""
    return ws.undo(session_id, expected_version=expected_version)


def mesh_trace(ws: Workspace, session_id: str) -> dict:
    """Read the chronological record of repair decisions for one session."""
    return {"events": ws.trace(session_id)}


def mesh_export(
    ws: Workspace,
    session_id: str,
    output: str,
    accept_review: bool = False,
    expected_version: int | None = None,
) -> dict:
    """Save a mesh_open preview to a new file at the approved expected_version. Review-only geometry also requires accept_review. For mesh_fix use mesh_deliver."""
    surface, state = ws.snapshot(session_id, expected_version=expected_version)
    status = state["status"]
    if status != "ready" and not (status == "needs_review" and accept_review):
        raise ValueError(
            f"Export refused for status {status!r}. Inspect review reasons before accepting a candidate."
        )
    return {
        "path": str(save_mesh(surface, output)),
        "version": state["version"],
        "digest": surface.digest,
        "status": status,
    }


def blender_open(ws: Workspace, blend_file: str, object_name: str) -> dict:
    """Start a preview of geometry from a named object in a saved .blend for blender_copy. For advanced attribute workflows use blender_open_object."""
    from .blender import import_object

    return import_object(ws, blend_file, object_name)


def blender_copy(
    ws: Workspace,
    session_id: str,
    output: str,
    accept_review: bool = False,
    geometry_only: bool = False,
    expected_version: int | None = None,
) -> dict:
    """Write a separate Blender scene. Pass the approved expected_version. geometry_only permits attribute loss."""
    from .blender import export_object

    return export_object(
        ws,
        session_id,
        output,
        accept_review=accept_review,
        geometry_only=geometry_only,
        expected_version=expected_version,
    )


@dataclass(frozen=True)
class Tool:
    """Derive the discovery schema and validate calls from one handler signature."""

    family: str
    handler: Callable[..., dict]

    @property
    def name(self) -> str:
        return self.handler.__name__

    def schema(self) -> dict:
        hints = get_type_hints(self.handler)
        properties = {}
        required = []
        for name, param in list(signature(self.handler).parameters.items())[1:]:
            hint = hints[name]
            if get_origin(hint) is Literal:
                rule = {"type": "string", "enum": list(get_args(hint))}
            elif hint is str:
                rule = {"type": "string", "minLength": 1}
            elif hint is int:
                rule = {"type": "integer", "minimum": 0}
            elif hint == (int | None):
                rule = {"type": ["integer", "null"], "minimum": 0}
            elif hint is bool:
                rule = {"type": "boolean"}
            else:
                raise TypeError(f"Unsupported tool parameter {name!r}")
            if param.default is Parameter.empty:
                required.append(name)
            else:
                rule["default"] = param.default
            properties[name] = rule
        return {
            "type": "object",
            "properties": properties,
            "required": required,
            "additionalProperties": False,
        }

    def describe(self) -> dict:
        return {
            "name": self.name,
            "description": self.handler.__doc__,
            "inputSchema": self.schema(),
            "_meta": {"agentic-mesh/family": self.family},
        }

    def invoke(self, ws: Workspace, arguments: dict) -> dict:
        schema = self.schema()
        signature(self.handler).bind(ws, **arguments)
        for key, value in arguments.items():
            rule = schema["properties"][key]
            kind = rule["type"]
            if kind == "string" and (not isinstance(value, str) or not value):
                raise ValueError(f"{key} must be a non-empty string")
            if kind == ["integer", "null"] and value is None:
                continue
            if kind in ("integer", ["integer", "null"]) and (
                type(value) is not int or value < 0
            ):
                raise ValueError(f"{key} must be a nonnegative integer")
            if kind == "boolean" and type(value) is not bool:
                raise ValueError(f"{key} must be a boolean")
            if "enum" in rule and value not in rule["enum"]:
                raise ValueError(f"{key} must be one of {rule['enum']}")
        return self.handler(ws, **arguments)


TOOLS = {
    tool.name: tool
    for tool in (
        Tool("inspection", mesh_open),
        Tool("inspection", mesh_inspect),
        Tool("repair", mesh_propose),
        Tool("review", mesh_accept),
        Tool("review", mesh_reject),
        Tool("review", mesh_undo),
        Tool("review", mesh_trace),
        Tool("delivery", mesh_export),
        Tool("blender", blender_open),
        Tool("blender", blender_copy),
    )
}


_AUTO_GLB_GUIDE = (
    "For a static GLB use mesh_auto_repair. For authorized local crossing repair "
    "use untangle=true with the untangle extra. This requests separate closed geometry "
    "and textured render copies. Use output_path and render_path only when status=ready "
    "and export_verified=true. Never deliver review-only files. "
)

_GLB_GUIDE = (
    "Use mesh_glb_audit for a static GLB with input_path and a fresh out_dir. "
    "Default inspection writes reports only. For requested review copies, "
    "call mesh_glb_audit with review=true on the original. Inspect candidate.path "
    "and candidate.residual_risks. A null candidate means no review copy. "
    "For closed geometry use strict=true instead, adding repair=true only if authorized. "
    "Require delivery_status=ready for that gate. Check appearance separately. "
    "For separate render and closed geometry GLBs from exact seams, request geometry_copy=true "
    "and require geometry_copy.status=ready for geometry_copy.geometry_path. "
    "Only add untangle=true for authorized local crossing repair. Never deliver review-only copies."
)


def _subset(cad, auto, core, glb):
    if sum(map(bool, (cad, auto, core, glb))) > 1:
        raise ValueError("Choose only one of --cad, --auto, --core or --glb")
    if glb:
        return advanced.GLB_TOOLS
    if core:
        return advanced.CORE_TOOLS
    if auto:
        return advanced.AUTO_TOOLS
    return advanced.CAD_TOOLS if cad else None


def tool_catalog(
    allow_code_execution=False, *, cad=False, auto=False, core=False, glb=False
) -> list[dict]:
    tools = advanced.catalog(allow_code_execution)
    names = _subset(cad, auto, core, glb)
    for tool in tools:
        if tool["name"] == "mesh_check":
            repair = "mesh_fix" if cad else "mesh_auto_repair"
            tool["description"] = (
                "Read-only. For authorized duplicate/degenerate face cleanup or winding repair, "
                f"see {repair}. A failed check may include an optional repair_option. "
                + tool["description"].removeprefix("Read-only. ")
            )
        if tool["name"] == "mesh_fix" and not cad:
            tool["description"] += " For a one-step report and verified copy use mesh_auto_repair."
    if names is not None:
        return [tool for tool in tools if tool["name"] in names]
    return [tool.describe() for tool in TOOLS.values()] + tools


def _rpc_error(request_id, code: int, message: str) -> dict:
    return {
        "jsonrpc": "2.0",
        "id": request_id,
        "error": {"code": code, "message": message},
    }


def _tool_result(value: dict, failed: bool = False) -> dict:
    return {
        "content": [
            {
                "type": "text",
                "text": json.dumps(value, allow_nan=False, ensure_ascii=True),
            }
        ],
        "structuredContent": value,
        "isError": failed,
    }


class StdioSession:
    """One client connection, negotiating the 2025-06-18 MCP tools protocol."""

    def __init__(
        self,
        workspace: Workspace,
        *,
        cad=False,
        auto=False,
        core=False,
        glb=False,
        project_dir=None,
        allow_code_execution=False,
        timeout=90,
        live_directory=None,
    ):
        self.workspace = workspace
        self.cad = cad
        self.auto = auto
        self.core = core
        self.glb = glb
        self.subset = _subset(cad, auto, core, glb)
        self.project_dir = project_dir
        self.allow_code_execution = allow_code_execution
        self.advanced = advanced.AdvancedSession(
            workspace.root / "advanced",
            blender_executable=os.environ.get("AGENTIC_MESH_BLENDER"),
            allow_code_execution=allow_code_execution,
            timeout=timeout,
            live_directory=live_directory,
        )
        self.phase = "new"

    def handle(self, request: Any) -> dict | None:
        if (
            not isinstance(request, dict)
            or request.get("jsonrpc") != "2.0"
            or not isinstance(request.get("method"), str)
        ):
            return _rpc_error(None, -32600, "Invalid JSON-RPC request")
        method = request["method"]
        if "id" not in request:
            if method == "notifications/initialized" and self.phase == "negotiated":
                self.phase = "ready"
            return None
        request_id = request["id"]
        if type(request_id) not in (int, str):
            return _rpc_error(None, -32600, "Invalid request ID")
        params = request.get("params", {})
        if not isinstance(params, dict):
            return _rpc_error(request_id, -32602, "params must be an object")
        if method == "ping":
            result = {}
        elif method == "initialize" and self.phase == "new":
            info = params.get("clientInfo")
            if not (
                isinstance(params.get("protocolVersion"), str)
                and isinstance(params.get("capabilities"), dict)
                and isinstance(info, dict)
                and all(isinstance(info.get(key), str) for key in ("name", "version"))
            ):
                return _rpc_error(
                    request_id,
                    -32602,
                    "Expected protocolVersion, clientInfo and capabilities",
                )
            self.phase = "negotiated"
            result = {
                "protocolVersion": "2025-06-18",
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {
                    "name": "mesh-repair-auto" if self.auto else "mesh-repair-mcp",
                    "version": __version__,
                },
            }
            if self.glb:
                result["instructions"] = _GLB_GUIDE
            elif self.auto or self.core:
                result["instructions"] = _AUTO_GLB_GUIDE
            elif self.subset is None:
                result["instructions"] = (
                    "For a local STL or geometry NPZ, mesh_check is read-only. "
                    "For authorized duplicate/degenerate face cleanup or winding correction, "
                    "mesh_auto_repair preserves the source and verifies a separate copy. "
                    "Keep the original profile and drawing constraints. Use output_path only "
                    "when ready and export_verified=true. Preserve already-ready files. "
                    "Review unknown checks and return design errors to CAD. "
                    + _AUTO_GLB_GUIDE + _GLB_GUIDE
                )
        elif self.phase != "ready":
            return _rpc_error(
                request_id,
                -32002,
                "Initialization and initialized notification required",
            )
        elif method == "tools/list":
            if "cursor" in params:
                return _rpc_error(request_id, -32602, "Unknown tool cursor")
            result = {
                "tools": tool_catalog(
                    self.allow_code_execution,
                    cad=self.cad,
                    auto=self.auto,
                    core=self.core,
                    glb=self.glb,
                )
            }
        elif method == "tools/call":
            name = params.get("name")
            if (
                not isinstance(name, str)
                or (self.subset is not None and name not in self.subset)
                or (name not in TOOLS and name not in self.advanced.names)
            ):
                return _rpc_error(request_id, -32602, "Unknown tool name")
            arguments = params.get("arguments", {})
            if not isinstance(arguments, dict):
                return _rpc_error(request_id, -32602, "arguments must be an object")
            try:
                if name in TOOLS:
                    result = _tool_result(TOOLS[name].invoke(self.workspace, arguments))
                else:
                    if self.subset is not None or name in {"mesh_auto_repair", "mesh_glb_audit"}:
                        # Keep workers in the launcher's cwd. Only asset paths
                        # use the CAD project, independently of session storage.
                        paths = arguments.copy()
                        for key in (
                            "input_path",
                            "reference_path",
                            "output_path",
                            "output_dir",
                            "out_dir",
                        ):
                            path = paths.get(key)
                            if isinstance(path, str) and path:
                                if "://" in path:
                                    raise ValueError(
                                        f"Use a local filesystem path for {key}."
                                    )
                                file = Path(path).expanduser()
                                if not file.is_absolute():
                                    if self.project_dir is None or file.anchor:
                                        raise ValueError(
                                            f"Use an absolute {key} or configure --project-dir for this CAD project."
                                        )
                                    file = self.project_dir / file
                                paths[key] = str(file)
                        params = {**params, "arguments": paths}
                    result = self.advanced.call(params)
                    if name == "mesh_check" and not result["isError"]:
                        report = result["structuredContent"]
                        advanced.suggest_cleanup(report, params["arguments"], cad=self.cad)
                        if "repair_option" in report:
                            result = _tool_result(report)
                    if result["isError"]:
                        error = result["structuredContent"]["error"]
                        if (
                            error.get("message")
                            == "unknown session_id in this workspace"
                        ):
                            error["next_step"] = (
                                "Use session_id from mesh_fix in this workspace."
                                if self.cad or self.core
                                else "Use an advanced session from mesh_session_open or mesh_fix. For mesh_open preview IDs, call mesh_inspect."
                            )
                            result = _tool_result({"error": error}, failed=True)
            except ProtocolError as error:
                return _rpc_error(request_id, error.code, str(error))
            except (
                TypeError,
                ValueError,
                OSError,
                RuntimeError,
                sqlite3.Error,
                KeyError,
            ) as error:
                failure = {
                    "code": getattr(error, "code", "tool_error"),
                    "message": str(error),
                }
                if failure["code"] in {"stale_candidate", "stale_version"}:
                    failure["next_step"] = (
                        "Call mesh_inspect, review the current geometry, and retry only if that revision is intended."
                    )
                elif failure["code"] == "unknown_session":
                    failure["next_step"] = (
                        "Use a preview session from mesh_open. For mesh_session_open or mesh_fix IDs, call mesh_session_inspect."
                    )
                result = _tool_result(failure, failed=True)
        else:
            return _rpc_error(request_id, -32601, "Unknown method")
        return {"jsonrpc": "2.0", "id": request_id, "result": result}


def _reject_nonfinite(token):
    raise ValueError(f"Unsupported JSON number {token}")


def serve(workspace: Workspace, **options) -> None:
    session = StdioSession(workspace, **options)
    for line in sys.stdin.buffer:
        try:
            request = json.loads(
                line.decode("utf-8"),
                object_pairs_hook=_unique_keys,
                parse_constant=_reject_nonfinite,
            )
        except (ValueError, RecursionError):
            response = _rpc_error(None, -32700, "Invalid UTF-8 JSON message")
        else:
            try:
                response = session.handle(request)
            except Exception as error:
                print(f"MCP handler failed: {error}", file=sys.stderr)
                response = _rpc_error(
                    request.get("id") if isinstance(request, dict) else None,
                    -32603,
                    "Internal error",
                )
        if response is not None:
            print(json.dumps(response, allow_nan=False), flush=True)


def _summary(report):
    before = report["before"]
    current = report["current"]
    return "\n".join(
        [
            f"Revision {report['version']} | {report['status']}",
            f"Vertices: {before['vertices']} -> {current['vertices']}",
            f"Triangles: {before['triangles']} -> {current['triangles']}",
            *(f"Review: {reason}" for reason in report["review_reasons"]),
            f"Session: {report['session_id']}",
            f"Workspace: {report['workspace']}",
            f"Report: {Path(report['workspace']).parent / 'report.json'}",
            (
                f"Candidate: {report['output']}"
                if report["output"]
                else "Candidate retained in the workspace. Use mesh_export to write a reviewed file."
            ),
        ]
    )


def _unique_keys(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f"Repeated contract key {key!r}")
        obj[key] = value
    return obj


def _read_contract(path):
    if path is None:
        return {}
    contract = json.loads(
        path.expanduser().read_text(encoding="utf-8-sig"),
        object_pairs_hook=_unique_keys,
        parse_constant=_reject_nonfinite,
    )
    if not isinstance(contract, dict):
        raise ValueError("A contract must be a JSON object")
    return contract


def _check_file(options):
    from zipfile import BadZipFile

    from mesh_repair_advanced.cad import mesh_check

    try:
        from .drawing_cli import read_drawing

        report = mesh_check(
            options.input,
            profile=options.profile,
            **read_drawing(options, _read_contract),
            reference_path=options.reference,
        )
        code = {"ready": 0, "failed": 1, "needs_review": 3}[report["status"]]
        if options.json or not sys.stdout.isatty() or report.get("questions"):
            print(json.dumps(report, allow_nan=False, indent=2))
        else:
            print(f"{report['status']} | {report['input_path']}")
            if report["scope"] == "geometry_only":
                print("  Geometry only. Drawing requirements were not supplied.")
            for key, check in report["checks"].items():
                print(f"  {check['status']}  {key}")
            for reason in report["review_reasons"]:
                print(f"  {reason}")
            print(report["next_step"])
        return code
    except (
        ValueError,
        TypeError,
        OSError,
        RuntimeError,
        OverflowError,
        BadZipFile,
    ) as exc:
        print(json.dumps({"status": "error", "error": str(exc)}))
        return 2


def _mcp_launcher(launcher, revision=None):
    if revision:
        import re

        if not re.fullmatch(r"[0-9a-f]{40}", revision) or launcher == "python":
            raise ValueError(
                "--source-revision requires a full lower-case commit SHA and uvx"
            )
        launcher = "uvx"
    # A uvx interpreter can disappear immediately after --no-cache runs.
    # A regular venv created by uv is stable, so UV alone is insufficient.
    cached = os.environ.get("UV") and Path(sys.prefix).parent.name.startswith(
        "archive-v"
    )
    if launcher == "uvx" or (launcher == "auto" and cached):
        uvx = shutil.which("uvx")
        if not uvx:
            raise ValueError(
                "Install uvx or generate the configuration from a persistent Python environment"
            )
        if revision:
            url = f"https://github.com/alphadl/mesh-repair-mcp/archive/{revision}.zip"
            return str(Path(uvx).absolute()), ["--from", url, "mesh-repair-mcp"]
        return str(Path(uvx).absolute()), [f"mesh-repair-mcp@{__version__}"]
    return sys.executable, ["-m", "agentic_mesh.interfaces", "mcp"]


def _check_core_launcher(core, args):
    # The first source checkout with --core still shares its version string
    # with the pre-core wheel. Never emit a command that wheel will reject.
    if core and args[:1] == ["mesh-repair-mcp@0.6.0"]:
        raise ValueError(
            "The published 0.6.0 launcher lacks --core. Use --launcher python "
            "from this checkout, or setup --source-revision with a reviewed commit."
        )


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["glb"]:
        from mesh_repair_advanced.glb import main as audit_glb

        return audit_glb(argv[1:])
    if argv[:1] == ["advanced"]:
        from mesh_repair_advanced.__main__ import main as advanced_cli

        return advanced_cli(argv[1:])
    if argv[:1] == ["cad-demo"]:
        from .plate_demo import main as demo_plates

        return demo_plates(argv[1:])
    parser = argparse.ArgumentParser(
        prog="mesh-repair",
        description="Inspect a triangle mesh and review proposed repairs.",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser(
        "advanced",
        help="Inspect files, edit sessions and run geometry benchmarks",
    )
    commands.add_parser("glb", help="Audit a static GLB, clean indices for review or check strict geometry")
    example = commands.add_parser("glb-demo", help="Generate and strictly verify a textured GLB repair")
    example.add_argument("--out", type=Path, required=True, help="New directory for the example")
    example.add_argument("--lang", choices=("en", "zh"), default="en")
    example.add_argument("--json", action="store_true")
    commands.add_parser("cad-demo", help="Generate and check four CAD plate fixtures")
    check = commands.add_parser(
        "check", help="Check a local mesh against a CAD contract without writing files"
    )
    check.add_argument("input", type=Path)
    from .drawing_cli import add_planning, drawing_options

    add_planning(commands)
    drawing_options(check)
    check.add_argument("--profile", choices=("solid", "surface"), default="solid")
    check.add_argument(
        "--reference", type=Path, help="Independent reference mesh. If neither deviation limit is set, both default to zero."
    )
    check.add_argument(
        "--json", action="store_true", help="Print a machine-readable verdict"
    )
    from .auto_cli import add_auto_parser

    add_auto_parser(commands)
    health = commands.add_parser("doctor", help="Check the local installation")
    health.add_argument(
        "--json", action="store_true", help="Print machine-readable checks"
    )
    health_mode = health.add_mutually_exclusive_group()
    health_mode.add_argument(
        "--blender", type=Path, help="Path to a Blender executable"
    )
    health_mode.add_argument(
        "--mcp", action="store_true", help="Test the selected MCP mode with local fixtures"
    )
    for action in ("setup", "install", "uninstall"):
        setup = commands.add_parser(
            action,
            help="Open the project setup window or install directly for one client"
            if action == "setup"
            else f"{action.capitalize()} project tools",
        )
        if action == "setup":
            setup.add_argument("client", choices=tuple(CLIENTS), nargs="?")
        else:
            setup.add_argument("client", choices=tuple(CLIENTS))
        setup.add_argument("--project-dir", type=Path, default=Path.cwd())
        setup.add_argument(
            "--dry-run",
            action="store_true",
            help="Preview without starting a server or editing files",
        )
        if action != "uninstall":
            setup.add_argument(
                "--upgrade",
                action="store_true",
                help="Upgrade an unchanged project entry after testing the new server; keep a backup",
            )
    for setup in (
        health,
        commands.choices["setup"],
        commands.choices["install"],
        commands.choices["uninstall"],
    ):
        setup.add_argument(
            "--mode",
            choices=MODES,
            default="auto" if setup is commands.choices["setup"] else "cad",
            help="Auto (2), CAD (4), Core (5), GLB (1), or the full catalog",
        )
        setup.add_argument(
            "--source-revision",
            help="Use uvx and pin the launcher to a reviewed commit of alphadl/mesh-repair-mcp",
        )
        setup.add_argument(
            "--launcher", choices=("auto", "python", "uvx"), default="auto"
        )
    demo_parser = commands.add_parser(
        "demo", help="Run a complete review on a generated tetrahedron"
    )
    demo_parser.add_argument(
        "--out-dir",
        type=Path,
        help="New directory for the session, candidate and report",
    )
    run = commands.add_parser(
        "run", help="Repair an input mesh and write a JSON report"
    )
    run.add_argument("input", type=Path)
    run.add_argument(
        "--out-dir",
        type=Path,
        help="New session directory (generated automatically if omitted)",
    )
    run.add_argument(
        "--save-candidate",
        action="store_true",
        help="Also write the current geometry for review",
    )
    for name, help_text in (
        ("mcp", "Serve tools over MCP stdio"),
        ("mcp-config", "Print a client configuration for a workspace"),
    ):
        sub = commands.add_parser(name, help=help_text)
        if name == "mcp-config":
            sub.add_argument(
                "--launcher",
                choices=("auto", "python", "uvx"),
                default="auto",
                help="Use this Python or a pinned uvx command. Auto detects uvx cache environments.",
            )
            sub.add_argument(
                "--client",
                choices=("generic", "claude", "cursor", "vscode", "codex"),
                default="generic",
                help="Generate JSON or a Codex TOML entry",
            )
        sub.add_argument(
            "--workspace",
            type=Path,
            default=None,
            help="Directory containing the session database (default: .mesh-repair-workspace)",
        )
        subset = sub.add_mutually_exclusive_group()
        subset.add_argument(
            "--auto",
            action="store_true",
            help="Expose only read-only check and one-step repair with reports",
        )
        subset.add_argument(
            "--cad",
            action="store_true",
            help="Expose only check, fix, compare and deliver",
        )
        subset.add_argument("--glb", action="store_true", help="Expose one GLB tool for audit, review cleanup and strict checks")
        subset.add_argument(
            "--core",
            action="store_true",
            help="Five local tools for both one-step reports and staged CAD delivery",
        )
        subset.add_argument(
            "--full",
            action="store_true",
            help="Use all standard tools, including preview sessions and Blender",
        )
        sub.add_argument(
            "--project-dir",
            type=Path,
            help="Base for relative files in a compact mode. Generated configs use the current directory by default.",
        )
        sub.add_argument(
            "--allow-code-execution",
            action="store_true",
            help="Enable the trusted Blender Python build tool",
        )
        sub.add_argument(
            "--timeout",
            type=float,
            default=90,
            help="Time limit in seconds for each advanced call",
        )
        sub.add_argument(
            "--live-directory",
            type=Path,
            help="Directory for an existing Blender live bridge",
        )
        sub.add_argument("--blender", type=Path, help="Path to a Blender executable")
    for command in (demo_parser, run):
        command.add_argument(
            "--json",
            action="store_true",
            help="Print the complete machine-readable report",
        )
    discovery = commands.add_parser(
        "tools", help="Browse MCP tools by family or print their JSON schemas"
    )
    filters = discovery.add_mutually_exclusive_group()
    filters.add_argument("--glb", action="store_true", help="Show only the GLB audit tool")
    filters.add_argument(
        "--auto", action="store_true", help="Show only the two auto tools"
    )
    filters.add_argument(
        "--cad", action="store_true", help="Show only the four CAD tools"
    )
    filters.add_argument(
        "--core", action="store_true", help="Show Auto and CAD tools together"
    )
    filters.add_argument(
        "--full", action="store_true", help="Show all standard tools (default)"
    )
    discovery.add_argument(
        "--list",
        action="store_true",
        help="Show tool names grouped by family (default: full JSON schemas)",
    )
    discovery.add_argument(
        "--allow-code-execution",
        action="store_true",
        help="Include the trusted build schema",
    )
    options = parser.parse_args(argv)
    if options.command == "doctor" and not options.mcp:
        from .doctor import doctor

        return doctor(blender=options.blender, as_json=options.json)
    if options.command == "glb-demo":
        from .glb_demo import run_demo

        return run_demo(options)
    if options.command == "auto":
        from .auto_cli import run_auto

        return run_auto(options, _read_contract)
    if options.command in ("plan", "plate-loop"):
        from .drawing_cli import run_planning

        return run_planning(options, _read_contract)
    if options.command == "check":
        return _check_file(options)
    try:
        if options.command in ("setup", "install", "uninstall", "doctor"):
            command, args = _mcp_launcher(options.launcher, options.source_revision)
            if options.command != "uninstall":
                _check_core_launcher(options.mode == "core", args)
            if options.command == "doctor":
                from .probe import probe

                entry = cad_entry(Path.cwd(), command, args, mode=options.mode)
                result = probe(command, entry["args"], mode=options.mode)
            else:
                root = options.project_dir.expanduser().resolve(strict=True)
                if not root.is_dir():
                    raise ValueError("--project-dir must be an existing directory")
                if options.client is None:
                    if options.upgrade:
                        raise ValueError(
                            "Choose a client for --upgrade, e.g. mesh-repair setup codex --upgrade --mode core --dry-run"
                        )
                    if options.dry_run:
                        raise ValueError(
                            "Choose a client for --dry-run, e.g. mesh-repair setup codex --dry-run"
                        )
                    from .setup_gui import run as run_setup

                    return run_setup(command, args, project=root, mode=options.mode)
                result = configure(
                    options.client,
                    root,
                    command,
                    args,
                    mode=options.mode,
                    remove=options.command == "uninstall",
                    dry_run=options.dry_run,
                    upgrade=getattr(options, "upgrade", False),
                )
            print(json.dumps(result, indent=2))
            return 0
        blender = getattr(options, "blender", None)
        if blender is not None:
            blender = blender.expanduser().resolve(strict=True)
            if not blender.is_file() or not os.access(blender, os.X_OK):
                raise ValueError("Select an executable Blender file")
        # Keep bare stdio and workspace-based launchers compatible with preview
        # sessions. New client configurations start with the two Auto tools.
        if options.command == "mcp-config" and not (
            options.cad
            or options.core
            or options.glb
            or options.full
            or options.workspace is not None
            or blender
            or options.live_directory
            or options.allow_code_execution
        ):
            options.auto = True
        if options.command in ("mcp", "mcp-config") and options.workspace is None:
            options.workspace = Path(".mesh-repair-workspace")
        project_dir = getattr(options, "project_dir", None)
        if project_dir is not None:
            if not (options.cad or options.auto or options.core or options.glb):
                raise ValueError("--project-dir requires --cad, --auto, --core or --glb")
            project_dir = project_dir.expanduser().resolve(strict=True)
            if not project_dir.is_dir():
                raise ValueError("--project-dir must be an existing directory")
        if options.command == "mcp":
            if blender is not None:
                os.environ["AGENTIC_MESH_BLENDER"] = str(blender)
            serve(
                Workspace(options.workspace),
                cad=options.cad,
                auto=options.auto,
                core=options.core,
                glb=options.glb,
                project_dir=project_dir,
                allow_code_execution=options.allow_code_execution,
                timeout=options.timeout,
                live_directory=options.live_directory,
            )
            return 0
        if options.command == "mcp-config":
            workspace = str(options.workspace.expanduser().resolve())
            command, args = _mcp_launcher(options.launcher)
            _check_core_launcher(options.core, args)
            if args[:1] == ["-m"] and (options.auto or options.core or options.glb):
                args = ["-I", *args]
            config = {"command": command, "args": [*args, "--workspace", workspace]}
            if options.cad or options.auto or options.core or options.glb:
                config["args"].extend(
                    [
                        "--auto"
                        if options.auto
                        else "--core"
                        if options.core
                        else "--glb"
                        if options.glb
                        else "--cad",
                        "--project-dir",
                        str(project_dir or Path.cwd()),
                    ]
                )
            if options.allow_code_execution:
                config["args"].append("--allow-code-execution")
            if options.live_directory:
                config["args"].extend(
                    [
                        "--live-directory",
                        str(options.live_directory.expanduser().resolve()),
                    ]
                )
            if options.timeout != 90:
                import math

                if not math.isfinite(options.timeout) or options.timeout <= 0:
                    raise ValueError("timeout must be finite and positive")
                config["args"].extend(["--timeout", str(options.timeout)])
            if blender is not None:
                config["env"] = {"AGENTIC_MESH_BLENDER": str(blender)}
            if options.client == "codex":
                print(codex_block(config), end="")
                return 0
            if options.client == "vscode":
                result = {"servers": {"mesh-repair-mcp": {"type": "stdio", **config}}}
            else:
                result = {"mcpServers": {"mesh-repair-mcp": config}}
        elif options.command == "tools":
            result = tool_catalog(
                options.allow_code_execution,
                cad=options.cad,
                auto=options.auto,
                core=options.core,
                glb=options.glb,
            )
            if options.list:
                families: dict[str, list[str]] = {}
                for tool in result:
                    family = tool["_meta"]["agentic-mesh/family"]
                    families.setdefault(family, []).append(tool["name"])
                for family, names in sorted(families.items()):
                    print(family.capitalize())
                    for name in sorted(names):
                        print(f"  {name}")
                return 0
        else:
            from .workflow import demo, run_file

            if options.command == "demo":
                result = demo(options.out_dir)
            else:
                result = run_file(
                    options.input,
                    options.out_dir,
                    save_candidate=options.save_candidate,
                )
        if (
            options.command in {"demo", "run"}
            and sys.stdout.isatty()
            and not options.json
        ):
            print(_summary(result))
        else:
            print(json.dumps(result, allow_nan=False, ensure_ascii=True, indent=2))
        return 0
    except (OSError, ValueError, RuntimeError, sqlite3.Error) as error:
        print(json.dumps({"error": str(error)}), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
