"""Explicit legacy-runtime forwarding for deployments that need old wire schemas."""

import os
import sys
from pathlib import Path


def _delegate(module):
    interpreter = os.getenv("MESH_REPAIR_LEGACY_PYTHON")
    if interpreter:
        # Preserve the venv symlink to select the intended interpreter environment.
        # A forwarding marker prevents accidental loops back into this adapter.
        if os.getenv("_MESH_REPAIR_FORWARDING") or not Path(interpreter).is_absolute():
            raise SystemExit(
                "Set MESH_REPAIR_LEGACY_PYTHON to a separate legacy environment's absolute interpreter path"
            )
        env = {**os.environ, "_MESH_REPAIR_FORWARDING": "1"}
        try:
            os.execve(
                interpreter, [interpreter, "-I", "-m", module, *sys.argv[1:]], env
            )
        except OSError as exc:
            raise SystemExit(
                f"Cannot run the configured legacy interpreter: {exc}"
            ) from exc


def main():
    _delegate("mesh_repair")
    from agentic_mesh.interfaces import main as workbench

    return workbench()


def mcp():
    _delegate("mesh_repair.mcp_server")
    from agentic_mesh.interfaces import main as workbench

    return workbench(["mcp", *sys.argv[1:]])
