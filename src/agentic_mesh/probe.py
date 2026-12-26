"""Exercise a generated stdio launcher with isolated files and session storage."""

import json
import math
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import numpy as np

from .advanced import AUTO_TOOLS, CAD_TOOLS, CORE_TOOLS, GLB_TOOLS
from .plate_demo import CONTRACT, plate, write_stl


def _expected_tools(mode):
    if mode == "glb":
        return sorted(GLB_TOOLS)
    if mode == "cad":
        return sorted(CAD_TOOLS)
    if mode == "auto":
        return sorted(AUTO_TOOLS)
    if mode == "core":
        return sorted(CORE_TOOLS)
    if mode == "full":
        from .interfaces import tool_catalog

        return sorted(tool["name"] for tool in tool_catalog())
    raise ValueError("Choose auto, cad, core, glb or full mode.")


def _stage(root, command, args, mode):
    """Preserve the project binding, substituting test paths for both directories."""
    project = root / "test project"
    project.mkdir()
    argv = [command]
    bound = False
    options = iter(args)
    for arg in options:
        key, sep, _ = arg.partition("=")
        if key in ("--workspace", "--project-dir"):
            if not sep:
                next(options, None)
            if key == "--project-dir":
                bound = True
                argv.extend([key, str(project)])
        else:
            argv.append(arg)
    argv.extend(["--workspace", str(root / "workspace")])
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
    ]

    def call(name, filename, **options):
        path = filename if bound else str(project / filename)
        messages.append(
            {
                "id": len(messages),
                "method": "tools/call",
                "params": {"name": name, "arguments": {"input_path": path, **options}},
            }
        )

    if mode == "glb":
        from .glb_demo import textured_sample

        (project / "textured.glb").write_bytes(textured_sample())
        call("mesh_glb_audit", "textured.glb", strict=True, repair=True,
             out_dir="review" if bound else str(project / "review"))
        call("mesh_glb_audit", "textured.glb", review=True,
             out_dir="indices" if bound else str(project / "indices"))
    else:
        for filename, dx in (("offset.stl", 0.5), ("nominal.stl", 0.0)):
            write_stl(project / filename, plate(dx=dx))
            call("mesh_check", filename, acceptance=CONTRACT)
        if mode != "cad":
            vertices = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]], dtype=float)
            # Duplicate a triangle so a no-op or a copy cannot pass verification.
            faces = [[0, 2, 1], [0, 1, 3], [0, 3, 2], [1, 2, 3], [0, 2, 1]]
            write_stl(project / "duplicate.stl", vertices[faces])
            call("mesh_auto_repair", "duplicate.stl", output_dir=str(root / "result"))
    wire = "".join(json.dumps({"jsonrpc": "2.0", **m}) + "\n" for m in messages)
    return argv, wire


def _spacing(check, expected, status):
    try:
        report = check["structuredContent"]
        holes = report["checks"]["holes"]
        spacing = holes["measured_spacing"]
        if (
            check["isError"] is not False
            or report["status"] != status
            or report["failed_checks"] != (["holes"] if status == "failed" else [])
            or holes["spacing_status"] != ("fail" if status == "failed" else "pass")
            or not math.isclose(spacing, expected, abs_tol=1e-5)
        ):
            raise ValueError
    except (ValueError, TypeError, KeyError, OverflowError) as exc:
        raise ValueError(
            f"mesh_check did not verify the {expected} mm hole spacing ({status})."
        ) from exc
    return round(spacing, 5)


def _verify_repair(result, root):
    """Reopen the saved STL independently of the server's export_verified flag."""
    from mesh_repair_advanced.cad import mesh_check

    try:
        info = result["structuredContent"]
        if (
            result["isError"] is not False
            or info["status"] != "ready"
            or info["export_verified"] is not True
        ):
            raise ValueError

        def output(key, suffix):
            path = Path(info[key]).resolve(strict=True)
            if (
                root / "result" not in path.parents
                or path.suffix.lower() != suffix
                or not path.is_file()
            ):
                raise ValueError
            return path

        html = output("report_path", ".html").read_text(encoding="utf-8")
        metadata = json.loads(output("json_path", ".json").read_text(encoding="utf-8"))
        model = output("output_path", ".stl")
        report = mesh_check(
            str(model),
            acceptance={
                "expected_components": 1,
                "expected_dimensions": [1, 1, 1],
                "expected_genus": 0,
            },
        )
        if (
            "<html" not in html.lower()
            or metadata["status"] != "ready"
            or metadata["export_verified"] is not True
            or metadata["output_path"] != info["output_path"]
            or report["status"] != "ready"
            or report["topology"]["num_faces"] != 4
            or report["topology"]["duplicate_faces"] != 0
        ):
            raise ValueError
    except (ValueError, OSError, RuntimeError, TypeError, KeyError) as exc:
        raise ValueError(
            "mesh_auto_repair failed the report or repaired STL readback check."
        ) from exc


def _summary(stdout, mode, expected, root):
    try:
        replies = [json.loads(line) for line in stdout.splitlines()]
        ids = list(range(1, 5 if mode in ("glb", "cad") else 6))
        if [r["id"] for r in replies] != ids or any(
            r["jsonrpc"] != "2.0" or "error" in r for r in replies
        ):
            raise ValueError
        init, catalog, *calls = [r["result"] for r in replies]
        server = init["serverInfo"]
        if (
            init["protocolVersion"] != "2025-06-18"
            or server["name"]
            != ("mesh-repair-auto" if mode == "auto" else "mesh-repair-mcp")
            or not isinstance(server["version"], str)
            or not server["version"]
        ):
            raise ValueError
        tools = sorted(item["name"] for item in catalog["tools"])
    except (ValueError, TypeError, KeyError, RecursionError) as exc:
        raise ValueError(
            "Invalid MCP response. Check the server version and launcher."
        ) from exc
    if tools != expected:
        raise ValueError(
            f"Expected {len(expected)} tools in {mode} mode. Check the launcher and server version."
        )
    if mode == "glb":
        from mesh_repair_advanced.glb import run_glb
        from hashlib import sha256

        try:
            info = calls[0]["structuredContent"]
            directory = root / "test project" / "review"
            candidate = directory / "candidate.glb"
            meta = json.loads((directory / "report.json").read_text(encoding="utf-8"))
            verified = run_glb(candidate, root / "reopened", strict=True)
            if (calls[0]["isError"] is not False or info["status"] != "repaired"
                    or info["delivery_status"] != "ready"
                    or verified["delivery_status"] != "ready"
                    or info["candidate"]["sha256"] != sha256(candidate.read_bytes()).hexdigest()
                    or meta["candidate"] != info["candidate"]
                    or info["candidate"]["removed_faces"] != 1
                    or info["candidate"]["readback"]["embedded_images_equal"] is not True
                    or "<html" not in (directory / "report.html").read_text(encoding="utf-8").lower()):
                raise ValueError
        except (ValueError, OSError, TypeError, KeyError, RuntimeError) as exc:
            raise ValueError("GLB probe failed strict textured copy verification.") from exc
        # The same file can pass strict geometry but must never be certified
        # by a review-only request. Check that this launcher exposes both.
        try:
            review = calls[1]["structuredContent"]
            copy = root / "test project" / "indices" / "candidate.glb"
            if (calls[1]["isError"] is not False or review["review"] is not True
                    or review["delivery_status"] != "needs_review"
                    or review["candidate"]["review_required"] is not True
                    or review["candidate"]["sha256"] != sha256(copy.read_bytes()).hexdigest()
                    or review["candidate"]["readback"]["index_order_verified"] is not True
                    or review["candidate"]["readback"]["topology_nonregression"] is not True):
                raise ValueError
        except (ValueError, OSError, TypeError, KeyError) as exc:
            raise ValueError("GLB probe failed review-only cleanup. Check the server version.") from exc
        return {"server": server["name"], "version": server["version"],
                "tools": tools, "glb_verified": True, "glb_review_verified": True}
    offset, nominal, *repair = calls
    summary = {
        "server": server["name"],
        "version": server["version"],
        "tools": tools,
        "measured_spacing": _spacing(offset, 40.5, "failed"),
        "nominal_spacing": _spacing(nominal, 40.0, "ready"),
    }
    if repair:
        _verify_repair(repair[0], root)
        summary["export_verified"] = True
    return summary


def probe(command: str, args: list[str], *, mode="cad", timeout: float = 60) -> dict:
    """Probe only a trusted launcher generated here, never a client's saved command."""
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("The MCP probe timeout must be finite and positive.")
    expected = _expected_tools(mode)
    try:
        with TemporaryDirectory(prefix="mesh-repair-probe-") as scratch:
            root = Path(scratch).resolve()
            argv, wire = _stage(root, command, args, mode)
            inputs = {p: p.read_bytes() for p in (root / "test project").iterdir() if p.is_file()}
            process = subprocess.run(
                argv,
                cwd=root,
                input=wire,
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
            )
            if not process.returncode:
                if any(
                    not p.is_file() or p.read_bytes() != data
                    for p, data in inputs.items()
                ):
                    raise ValueError("The MCP server changed a test input.")
                return _summary(process.stdout, mode, expected, root)
    except subprocess.TimeoutExpired as exc:
        raise ValueError(
            "MCP probe timed out. Check package availability and retry."
        ) from exc
    except OSError as exc:
        raise ValueError(f"Cannot launch the MCP probe. {exc}") from exc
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
