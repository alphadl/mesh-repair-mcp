"""Run the four CAD tools with a separate session store for each chosen folder."""

from hashlib import sha256
import os
from pathlib import Path

from agentic_mesh.interfaces import main


if __name__ == "__main__":
    project = Path(os.environ.get("MESH_REPAIR_PROJECT_DIR", ""))
    if not project.is_absolute() or not project.is_dir():
        raise SystemExit("Choose an existing CAD export folder in extension settings.")
    project = project.resolve()
    key = sha256(os.fsencode(project)).hexdigest()[:16]
    workspace = Path.home() / ".mesh-repair-workspace" / "desktop" / key
    raise SystemExit(
        main(
            [
                "mcp",
                "--cad",
                "--project-dir",
                str(project),
                "--workspace",
                str(workspace),
            ]
        )
    )
