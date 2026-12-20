"""Build the Claude Desktop bundle without a network connection or npm."""

import argparse
from pathlib import Path
from zipfile import ZipFile, ZipInfo


ROOT = Path(__file__).resolve().parents[1]


def build(out):
    # Keep generated uv environments, lock files and local data out of the archive.
    files = [
        ROOT / "desktop" / name
        for name in ("manifest.json", "pyproject.toml", "server.py")
    ]
    files.append(ROOT / "LICENSE")
    out.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(out, "w") as archive:
        for path in files:
            # Fixed timestamps, UNIX modes and line endings make builds reproducible.
            entry = ZipInfo(path.name)
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out", type=Path, default=ROOT / "dist" / "mesh-repair-mcp.mcpb"
    )
    args = parser.parse_args()
    build(args.out)
    print(args.out)
