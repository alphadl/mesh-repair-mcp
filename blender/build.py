"""Build with Blender's own packager. Test using an isolated Blender profile."""

import argparse
import hashlib
import os
from pathlib import Path
import subprocess
import tempfile
import tomllib
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
SOURCE = HERE / "mesh_repair_mcp"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="Output directory")
    parser.add_argument("--blender", default="blender", help="Blender executable")
    parser.add_argument("--test", action="store_true", help="Install ZIP and run background tests")
    args = parser.parse_args()
    manifest = tomllib.loads((SOURCE / "blender_manifest.toml").read_text(encoding="utf-8"))
    if manifest.get("license") != ["SPDX:GPL-3.0-or-later"]:
        raise RuntimeError("Expected the standalone Blender extension license")
    out = args.out.resolve()
    if out.is_relative_to(SOURCE):
        parser.error("Write the ZIP outside the extension package")
    out.mkdir(parents=True, exist_ok=True)
    archive = out / f"{manifest['id']}-{manifest['version']}.zip"
    with tempfile.TemporaryDirectory() as temp:
        env = os.environ.copy()
        for key in ("CONFIG", "SCRIPTS", "EXTENSIONS"):
            user_dir = Path(temp) / key.lower()
            user_dir.mkdir()
            env["BLENDER_USER_" + key] = str(user_dir)
        env["BLENDER_USER_RESOURCES"] = temp

        def run(*cmd):
            subprocess.run([args.blender, "--background", "--disable-autoexec", *cmd],
                           env=env, check=True)

        run("--command", "extension", "build", "--source-dir", SOURCE,
            "--output-filepath", archive)
        run("--command", "extension", "validate", archive)
        with ZipFile(archive) as package:
            files = {"blender_manifest.toml", "LICENSE", "__init__.py", "geometry.py"}
            if sorted(package.namelist()) != sorted(files):
                raise RuntimeError("Unexpected ZIP contents")
            for name in files:
                if package.read(name) != (SOURCE / name).read_bytes():
                    raise RuntimeError(f"Archive differs from source: {name}")
        if args.test:
            run("--command", "extension", "install-file", "--repo", "user_default",
                "--enable", archive)
            run("--python-exit-code", "1", "--python", HERE / "test_extension.py")
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    archive.with_suffix(".zip.sha256").write_text(f"{digest}  {archive.name}\n", encoding="ascii")
    print(archive, digest)


if __name__ == "__main__":
    main()
