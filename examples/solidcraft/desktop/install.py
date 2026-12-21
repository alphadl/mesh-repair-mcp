"""Install the SolidCraft launcher in a fresh user-owned environment."""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import venv

VERSION = "0.6.0"


def install(parent, wheel_dir=None):
    if sys.version_info < (3, 10):
        raise SystemExit("Install Python 3.10 or later, then run this installer again.")
    parent = parent.expanduser().absolute()
    parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    # Never update an executable the user has previously approved in the CAD app.
    root = Path(tempfile.mkdtemp(prefix=f"viewer-{VERSION}-", dir=parent))
    print(f"Creating a new environment in {root}", flush=True)
    venv.EnvBuilder(with_pip=True).create(root)
    programs = root / ("Scripts" if os.name == "nt" else "bin")
    suffix = ".exe" if os.name == "nt" else ""
    python = programs / ("python" + suffix)
    args = [str(python), "-I", "-m", "pip", "--isolated", "install",
            "--no-input", "--disable-pip-version-check", "--only-binary=:all:"]
    if wheel_dir:
        args += ["--no-index", "--find-links", str(wheel_dir.resolve())]
    subprocess.run([*args, f"mesh-repair-mcp=={VERSION}"], check=True)
    launcher = programs / ("mesh-repair-view" + suffix)
    with tempfile.TemporaryDirectory(dir=root) as scratch:
        out = Path(scratch)
        subprocess.run([str(python), "-I", "-m", "mesh_repair", "cad-demo",
                        "--out", str(out / "test")], check=True, stdout=subprocess.DEVNULL)
        for name, code, result in [("nominal", 0, "ready"), ("offset", 1, "failed")]:
            run = subprocess.run([str(launcher), "--no-open", f"--out-dir={out}",
                                  f"--contract={out / 'test' / 'plate.json'}",
                                  str(out / "test" / (name + ".stl"))],
                                 stdout=subprocess.DEVNULL)
            lines = (out / "mesh-check.txt").read_text(encoding="ascii").splitlines()
            if run.returncode != code or lines[:2] != ["MESH-CHECK/1", result]:
                raise SystemExit("The viewer self-test failed. Do not register this copy.")
    reports = Path.home() / "MeshRepairReports"
    directions = (
        "Two test parts checked successfully. Open SolidCraft desktop.\n"
        "Insert > Files > Send to App > Add app...\n"
        "Name: Mesh Repair\n"
        f"Program: {launcher}\n"
        "Format: STL\n"
        "Arguments (one line):\n{file}\n\n"
        "This checks geometry. Add --contract=/absolute/path/to/drawing.json on its own line "
        "for drawing checks. Use a drawing matching your part.\n"
        f"Reports: {reports}\n"
        "Optional panel: https://workshop.solidcraft.io/plugin/alphadl/mesh-check-viewer\n"
    )
    (root / "Send-to-App.txt").write_text(directions, encoding="utf-8")
    print(directions)
    print(f"Save these settings from {root / 'Send-to-App.txt'}")
    return launcher


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--parent", type=Path, default=Path.home() / "MeshRepairTools")
    parser.add_argument("--offline", type=Path, metavar="WHEELS",
                        help="Use only trusted local wheels for Mesh Repair MCP and NumPy")
    options = parser.parse_args()
    install(options.parent, options.offline)
