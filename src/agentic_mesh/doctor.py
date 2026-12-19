"""Report local capabilities and exercise the geometry path in a temporary folder."""

from importlib.util import find_spec
import json
import os
from pathlib import Path
import platform
import tempfile

import numpy as np

from mesh_repair_advanced.cad import mesh_check
from mesh_repair_advanced.io import save_mesh
from mesh_repair_advanced.models import MeshData
from mesh_repair_advanced.runtime.runner import resolve_blender_executable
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
    found = resolve_blender_executable(configured)
    if not found or not Path(found).is_file() or not os.access(found, os.X_OK):
        found = None
        if configured is not None:
            problems.append(
                "Set --blender to an executable file or omit it for geometry-only use."
            )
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
    data = {
        "ok": not problems,
        "version": __version__,
        "python": platform.python_version(),
        "numpy": np.__version__,
        "stl_round_trip": result,
        "cad_tools": tools,
        "trimesh_available": find_spec("trimesh") is not None,
        "blender_executable": found,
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
                "trimesh detected"
                if data["trimesh_available"]
                else "optional, install the assets extra"
            )
        )
        print("Blender executable  " + (found or "optional, not detected"))
        for issue in problems:
            print("Check  " + issue)
        if not problems:
            print("Try  mesh-repair cad-demo --out plate-demo")
    return 2 if problems else 0
