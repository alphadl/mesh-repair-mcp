"""Report local capabilities and exercise the geometry path in a temporary folder."""

import json
import os
from pathlib import Path
import platform
import tempfile

import numpy as np

from mesh_repair_advanced.cad import mesh_check
from mesh_repair_advanced.dependencies import dependency_report
from mesh_repair_advanced.io import save_mesh
from mesh_repair_advanced.models import MeshData
from mesh_repair_advanced.runtime.runner import BlenderRunner, resolve_blender_executable
from . import __version__


def _round_trip():
    tetra = MeshData(
        [[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]],
        [[0, 2, 1], [0, 1, 3], [0, 3, 2], [1, 2, 3]],
    )
    with tempfile.TemporaryDirectory(prefix="mesh-repair-doctor-") as temp:
        path = save_mesh(tetra, Path(temp) / "probe.stl")
        return mesh_check(
            str(path),
            acceptance={
                "expected_components": 1,
                "expected_dimensions": [1, 1, 1],
                "expected_genus": 0,
            },
        )["status"]


def doctor(*, blender=None, as_json=False):
    """Missing optional extras are fine. An explicit unusable path is an error."""
    from .interfaces import tool_catalog
    from .advanced import CAD_TOOLS

    configured = blender if blender is not None else os.getenv("AGENTIC_MESH_BLENDER")
    problems = []
    version = None
    state = "not_detected"
    found = resolve_blender_executable(configured)
    if not found or not Path(found).is_file() or not os.access(found, os.X_OK):
        found = None
        if configured is not None:
            state = "failed"
            problems.append(
                "Set --blender to an executable file or omit it for geometry-only use."
            )
    elif configured is None:
        state = "detected"
    else:
        state = "failed"
        try:
            reply = BlenderRunner(executable=found, timeout=20).call("scene_info")
            scene = reply.get("result") or {}
            if (reply.get("ok") is True and isinstance(scene, dict)
                    and isinstance(scene.get("scene"), str) and scene["scene"]
                    and isinstance(scene.get("objects"), list)
                    and isinstance(scene.get("blender_version"), str) and scene["blender_version"]):
                version = scene["blender_version"]
                state = "verified"
            else:
                reason = (reply.get("error") or {}).get("code", "invalid_scene")
                problems.append(f"Blender scene probe failed ({reason}). Check the executable.")
        except (OSError, RuntimeError, ValueError, KeyError, TypeError, AttributeError) as exc:
            problems.append(f"Blender scene probe failed ({type(exc).__name__}).")
    try:
        result = _round_trip()
        if result != "ready":
            problems.append("The STL test solid did not pass verification.")
    except (OSError, RuntimeError, ValueError) as exc:
        result = "error"
        problems.append(str(exc))
    tools = sorted(s["name"] for s in tool_catalog(cad=True))
    if set(tools) != CAD_TOOLS:
        problems.append(
            "CAD tool discovery is incomplete. Reinstall mesh-repair-mcp in this environment."
        )
    capabilities = dependency_report()
    optional = capabilities["optional_dependencies"]
    data = {
        "ok": not problems,
        "version": __version__,
        "python": platform.python_version(),
        "numpy": np.__version__,
        "stl_round_trip": result,
        "cad_tools": tools,
        **capabilities,
        "trimesh_available": optional["trimesh"]["available"],
        "blender_executable": found,
        "blender_status": state,
        "blender_version": version,
        "problems": problems,
    }
    if as_json:
        print(json.dumps(data, allow_nan=False))
    else:
        print(
            f"Mesh Repair MCP {__version__}  |  Python {data['python']}  |  NumPy {np.__version__}"
        )
        print(f"STL write, reload and verification  {result}")
        print("CAD tools  " + ", ".join(tools))
        print(
            "Additional exchange formats  "
            + (
                f"trimesh {optional['trimesh']['version']}"
                if data["trimesh_available"]
                else "optional, run " + optional["trimesh"]["install"]
            )
        )
        print("Geometry inputs  " + ", ".join(data["input_formats"]))
        print("Geometry outputs  " + ", ".join(data["output_formats"]))
        native = optional["native"]
        print("Native backend  " + (
            "available" if native["available"]
            else "optional, unavailable " + ", ".join(native["unavailable"])
        ))
        print(f"Blender  {state}  {version or ''}  {found or ''}".rstrip())
        for issue in problems:
            print("Check  " + issue)
        if not problems:
            print("Try  mesh-repair cad-demo --out plate-demo")
    return 2 if problems else 0
