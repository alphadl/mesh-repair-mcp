"""Build the Claude Desktop bundle without a network connection or npm."""

import argparse
import json
from pathlib import Path
import re
from zipfile import ZipFile, ZipInfo


ROOT = Path(__file__).resolve().parents[1]


def build(out, *, auto=False, revision=None):
    if revision is not None:
        if not auto:
            raise ValueError("--revision requires --auto")
        if not re.fullmatch(r"[0-9a-f]{40}", revision):
            raise ValueError("--revision must contain exactly 40 lowercase hex digits")

    # Keep generated uv environments, lock files and local data out of the archive.
    base = ROOT / "desktop"
    if auto:
        base = base / "auto"
    project = base / ("pyproject.toml.in" if auto else "pyproject.toml")
    files = {
        "manifest.json": base / "manifest.json",
        "pyproject.toml": project,
        "server.py": base / "server.py",
        "LICENSE": ROOT / "LICENSE",
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(out, "w") as archive:
        for name, path in files.items():
            # Fixed timestamps, UNIX modes and line endings make builds reproducible.
            entry = ZipInfo(name)
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            content = path.read_text(encoding="utf-8")
            if auto and path == project:
                version = json.loads(
                    files["manifest.json"].read_text(encoding="utf-8")
                )["version"]
                dependency = f"mesh-repair-mcp=={version}"
                if revision:
                    dependency = (
                        "mesh-repair-mcp @ https://github.com/alphadl/"
                        f"mesh-repair-mcp/archive/{revision}.zip"
                    )
                content = content.format(version=version, dependency=dependency)
            archive.writestr(entry, content)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--auto", action="store_true", help="Build the Auto extension")
    parser.add_argument(
        "--revision", help="Optional development-only Auto server commit SHA"
    )
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    filename = "mesh-repair-auto.mcpb" if args.auto else "mesh-repair-mcp.mcpb"
    out = args.out or ROOT / "dist" / filename
    try:
        build(out, auto=args.auto, revision=args.revision)
    except ValueError as exc:
        parser.error(str(exc))
    print(out)
