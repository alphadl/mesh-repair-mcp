"""Stage the Workshop package under its stable GitHub release filename."""

import json
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]


def stage(root, output):
    workshop = json.loads((root / "solidcraft-workshop.json").read_bytes())
    plugin = root / "examples/solidcraft/plugin"
    manifest = json.loads((plugin / "plugin.json").read_bytes())
    name = "mesh-check-viewer"
    if (workshop["kind"], workshop["id"], manifest["id"], workshop["version"]) != (
        "plugin", name, name, manifest["version"]
    ):
        raise ValueError("Mesh Check Viewer identity or version mismatch")
    package, = [entry["path"] for entry in workshop["files"] if entry["role"] == "package"]
    archive = root / package
    if archive != plugin / f"{name}-{manifest['version']}.zip":
        raise ValueError("Unexpected Workshop package path")
    module = manifest["runtime"]["module"]
    with ZipFile(archive) as z:
        if sorted(z.namelist()) != sorted(["plugin.json", module, "NOTICE.txt"]):
            raise ValueError("Unexpected plugin archive contents")
        if json.loads(z.read("plugin.json")) != manifest:
            raise ValueError("Packaged plugin.json differs from source")
        if not z.read(module).startswith(b"\x00asm"):
            raise ValueError("Missing WebAssembly module")
        if z.read("NOTICE.txt").decode().splitlines() != (plugin / "NOTICE.txt").read_text(
            encoding="utf-8"
        ).splitlines():
            raise ValueError("Packaged notices differ from source")
    target = output / f"{name}.zip"
    target.write_bytes(archive.read_bytes())
    return target


if __name__ == "__main__":
    print(stage(ROOT, Path.cwd()))
