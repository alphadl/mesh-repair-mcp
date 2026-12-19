"""Local CLI and JSONL function-tool transport (not a network/MCP server)."""

from __future__ import annotations

import argparse
from contextlib import redirect_stdout
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def _json(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


def _write_report(path, value, overwrite=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".mesh-report-", suffix=".json", dir=path.parent)
    temporary = Path(name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(
                json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
            )
        if overwrite:
            os.replace(temporary, path)
        else:
            os.link(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _once(request):
    from mesh_repair_advanced.tools import dispatch_tool

    # Python backend logging/prints cannot corrupt the function-tool response.
    with redirect_stdout(sys.stderr):
        return dispatch_tool(request)


def _worker(request, timeout):
    request_id = request.get("id") if isinstance(request, dict) else None
    try:
        run = subprocess.run(
            [sys.executable, "-m", "mesh_repair_advanced", "request"],
            input=_json(request),
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        if run.stderr:
            print(run.stderr[-8192:], end="", file=sys.stderr)
        if run.returncode:
            return {
                "id": request_id,
                "ok": False,
                "error": {
                    "code": "worker_failed",
                    "message": f"Repair worker exited with code {run.returncode}; no success is inferred",
                },
            }
        try:
            return json.loads(run.stdout)
        except ValueError:
            return {
                "id": request_id,
                "ok": False,
                "error": {
                    "code": "worker_protocol_error",
                    "message": "Repair worker did not return a single JSON response",
                },
            }
    except subprocess.TimeoutExpired:
        return {
            "id": request_id,
            "ok": False,
            "error": {
                "code": "timeout",
                "message": f"Repair worker exceeded {timeout:g} seconds and was terminated",
            },
        }


def _serve(args):
    if (
        args.max_requests < 1
        or args.max_requests > 100000
        or not math.isfinite(args.timeout)
        or args.timeout <= 0
    ):
        raise ValueError(
            "max_requests must be 1..100000 and timeout must be finite and positive"
        )
    for _ in range(args.max_requests):
        line = sys.stdin.readline(1024 * 1024 + 1)
        if not line:
            break
        if len(line) > 1024 * 1024:
            print(
                _json(
                    {
                        "id": None,
                        "ok": False,
                        "error": {
                            "code": "request_too_large",
                            "message": "JSONL request exceeds 1 MiB",
                        },
                    }
                ),
                flush=True,
            )
            return 2
        if not line.strip():
            continue
        try:
            request = json.loads(line)
            response = _worker(request, args.timeout)
        except (ValueError, TypeError) as exc:
            response = {
                "id": None,
                "ok": False,
                "error": {"code": "invalid_json", "message": str(exc)},
            }
        print(_json(response), flush=True)
    return 0


def _run_summary(report):
    before, after = report["before"], report["after"]
    lines = [
        f"Geometry status: {report['status']}",
        f"Vertices: {before['num_vertices']} -> {after['num_vertices']}",
        f"Triangles: {before['num_faces']} -> {after['num_faces']}",
    ]
    for action in report["actions"]:
        lines.append(f"  {action['operation']}: {action['status']}")
    for reason in report["review_reasons"]:
        lines.append(f"  Review: {reason}")
    if report["candidate"]:
        lines.append(f"Candidate: {report['candidate']}")
    elif report["status"] == "needs_review":
        lines.append("The candidate is saved in the session for review.")
    lines.extend(
        [
            f"Report: {report['report']}",
            f"Workspace: {report['workspace']}",
            f"Session: {report['session_id']} (version {report['version']})",
        ]
    )
    return "\n".join(lines)


def main(argv=None):
    arguments = list(sys.argv[1:] if argv is None else argv)
    if arguments and arguments[0] == "mcp":
        from mesh_repair_advanced.mcp_server import main as mcp_main

        return mcp_main(arguments[1:])
    if arguments[:1] == ["evaluate-manifest"]:
        from .asset_manifest import main as evaluate_manifest

        return evaluate_manifest(arguments[1:])
    if arguments and arguments[0] == "benchmark":
        from mesh_repair_advanced.benchmark import main as benchmark_main

        return benchmark_main(arguments[1:])
    if arguments and arguments[0] in ("agent-tools", "agent-request"):
        agent = argparse.ArgumentParser(
            description="Persistent provider-neutral mesh tools"
        )
        agent.add_argument("command", choices=["agent-tools", "agent-request"])
        agent.add_argument(
            "--workspace", default=str(Path.cwd() / "outputs" / "agent_workspace")
        )
        agent.add_argument("--blender")
        agent.add_argument("--live-directory")
        agent.add_argument("--timeout", type=float, default=90)
        agent.add_argument("--allow-code-execution", action="store_true")
        settings = agent.parse_args(arguments)
        from mesh_repair_advanced.agent_tools import (
            dispatch_agent_tool,
            list_agent_tools,
        )

        if settings.command == "agent-tools":
            print(
                _json(
                    list_agent_tools(allow_code_execution=settings.allow_code_execution)
                )
            )
            return 0
        try:
            raw = sys.stdin.read(1024 * 1024 + 1)
            if len(raw) > 1024 * 1024:
                raise ValueError("Request exceeds 1 MiB")
            with redirect_stdout(sys.stderr):
                reply = dispatch_agent_tool(
                    json.loads(raw),
                    workspace_root=settings.workspace,
                    blender_executable=settings.blender,
                    timeout=settings.timeout,
                    live_directory=settings.live_directory,
                    allow_code_execution=settings.allow_code_execution,
                )
            print(_json(reply))
            return 0 if reply["ok"] else 1
        except Exception as exc:
            print(
                _json(
                    {"ok": False, "error": {"code": "cli_error", "message": str(exc)}}
                )
            )
            return 1
    parser = argparse.ArgumentParser(
        description="Inspect and repair triangle meshes with auditable, versioned actions.",
        epilog=(
            "Other commands: agent-tools (JSON schemas), agent-request (single JSON tool request), "
            "mcp (stdio server), benchmark (synthetic cases) and evaluate-manifest (your assets). "
            "Run each command with --help for details."
        ),
    )
    commands = parser.add_subparsers(dest="command", required=True)
    config = commands.add_parser(
        "mcp-config", help="Print a stdio MCP client configuration as JSON"
    )
    config.add_argument(
        "--workspace", required=True, help="Directory for persistent repair sessions"
    )
    config.add_argument("--blender", help="Optional path to the Blender executable")
    demo = commands.add_parser("demo", help="Try a complete repair on a generated mesh")
    demo.add_argument(
        "--out-dir", help="New directory for the sample, candidate, report and session"
    )
    demo.add_argument(
        "--json", action="store_true", help="Print the full machine-readable report"
    )
    run = commands.add_parser(
        "run", help="Run the built-in repair agent on a local geometry file"
    )
    run.add_argument(
        "input",
        help="Input NPZ or STL. Other exchange formats require the assets extra.",
    )
    run.add_argument(
        "--out-dir",
        help="New directory for outputs (default: a fresh mesh-run-* directory)",
    )
    run.add_argument(
        "--geometry-only",
        action="store_true",
        help="Allow dropping attributes and flattening scenes",
    )
    run.add_argument(
        "--save-candidate",
        action="store_true",
        help="Export geometry NPZ even when review is needed",
    )
    run.add_argument(
        "--json", action="store_true", help="Print the full machine-readable report"
    )
    inspect = commands.add_parser("inspect", help="Read-only diagnosis")
    inspect.add_argument("input")
    inspect.add_argument(
        "--backend", choices=["auto", "numpy", "blender", "native"], default="auto"
    )
    repair = commands.add_parser("repair", help="Repair into a distinct output file")
    repair.add_argument("input")
    repair.add_argument("--output", required=True)
    repair.add_argument(
        "--backend", choices=["auto", "numpy", "blender", "native"], default="auto"
    )
    repair.add_argument(
        "--profile", choices=["surface", "solid", "aigc"], default="surface"
    )
    repair.add_argument("--geometry-only", action="store_true")
    repair.add_argument("--overwrite", action="store_true")
    repair.add_argument("--report")
    repair.add_argument("--checkpoint-dir")
    commands.add_parser(
        "tools", help="Emit framework-neutral JSON function-tool schemas"
    )
    commands.add_parser("request", help="Execute one JSON tool request from stdin")
    serve = commands.add_parser(
        "serve", help="JSONL over stdin/stdout, isolated worker per request"
    )
    serve.add_argument("--timeout", type=float, default=90)
    serve.add_argument("--max-requests", type=int, default=1000)
    args = parser.parse_args(argv)
    try:
        if args.command == "mcp-config":
            server_args = [
                "-m",
                "mesh_repair_advanced.mcp_server",
                "--workspace",
                str(Path(args.workspace).expanduser().resolve()),
            ]
            if args.blender:
                server_args.extend(
                    ["--blender", str(Path(args.blender).expanduser().resolve())]
                )
            # Keep a venv's interpreter symlink so the client uses its installed packages.
            server = {"command": os.path.abspath(sys.executable), "args": server_args}
            print(json.dumps({"mcpServers": {"mesh-repair": server}}, indent=2))
            return 0
        if args.command in {"demo", "run"}:
            from mesh_repair_advanced.workflow import run_demo, run_repair

            if args.command == "demo":
                summary = run_demo(out_dir=args.out_dir)
            else:
                summary = run_repair(
                    args.input,
                    out_dir=args.out_dir,
                    geometry_only=args.geometry_only,
                    save_candidate=args.save_candidate,
                )
            if args.json:
                print(_json(summary))
            else:
                print(_run_summary(summary))
            return 1 if summary["status"] == "failed" else 0
        if args.command == "serve":
            return _serve(args)
        if args.command == "tools":
            from mesh_repair_advanced.tools import list_repair_tools

            print(_json(list_repair_tools()))
            return 0
        if args.command == "request":
            raw = sys.stdin.read(1024 * 1024 + 1)
            if len(raw) > 1024 * 1024:
                raise ValueError("Request exceeds 1 MiB")
            response = _once(json.loads(raw))
        elif args.command == "inspect":
            response = _once(
                {
                    "name": "mesh_inspect",
                    "arguments": {"input_path": args.input, "backend": args.backend},
                }
            )
        else:
            if args.report:
                report = Path(args.report).expanduser().resolve()
                if report in {
                    Path(args.input).expanduser().resolve(),
                    Path(args.output).expanduser().resolve(),
                }:
                    raise ValueError(
                        "Report path must differ from both input and output asset paths"
                    )
                if report.exists() and not args.overwrite:
                    raise ValueError(
                        "Report already exists; choose a new path or set --overwrite"
                    )
            response = _once(
                {
                    "name": "mesh_repair",
                    "arguments": {
                        "input_path": args.input,
                        "output_path": args.output,
                        "backend": args.backend,
                        "profile": args.profile,
                        "geometry_only": args.geometry_only,
                        "overwrite": args.overwrite,
                        **(
                            {"checkpoint_dir": args.checkpoint_dir}
                            if args.checkpoint_dir
                            else {}
                        ),
                    },
                }
            )
            if args.report:
                _write_report(
                    Path(args.report).expanduser().resolve(),
                    response,
                    overwrite=args.overwrite,
                )
        print(_json(response))
        return 0 if response.get("ok") else 1
    except Exception as exc:
        print(
            _json(
                {
                    "id": None,
                    "ok": False,
                    "error": {"code": "cli_error", "message": str(exc)},
                }
            )
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
