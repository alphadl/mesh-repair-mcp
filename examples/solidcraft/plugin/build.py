"""Build or recheck the offline panel with SolidCraft's real plugin host."""

import argparse
import hashlib
import json
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MANIFEST = json.loads((ROOT / "plugin.json").read_bytes())
NAME = MANIFEST["id"]
MODULE = MANIFEST["runtime"]["module"]
ARCHIVE = ROOT / f"{NAME}-{MANIFEST['version']}.zip"
WIT_SHA256 = "ec29758f2b24ca2e0f6d22eef54902abffe4a64c82a485ad0f23f500d0a186c7"


def run(*args):
    subprocess.run(args, check=True)


def build(folder, wit):
    src, target = folder / "src", folder / "target"
    src.mkdir()
    (src / "wit").mkdir()
    interface = wit.read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(interface).hexdigest() != WIT_SHA256:
        raise SystemExit("Expected crates/craft-plugin/wit/plugin.wit from SolidCraft v0.68.0")
    (src / "wit" / "plugin.wit").write_bytes(interface)
    for name in ("Cargo.toml", "Cargo.lock"):
        shutil.copyfile(ROOT / name, src / name)
    shutil.copytree(ROOT / "src", src / "src")
    run("cargo", "build", "--release", "--locked", "--target", "wasm32-unknown-unknown",
        "--target-dir", target, "--manifest-path", src / "Cargo.toml")
    module = folder / MODULE
    run("wasm-tools", "component", "new",
        target / "wasm32-unknown-unknown/release/mesh_check_viewer.wasm", "-o", module)
    run("wasm-tools", "validate", module)
    archive = folder / ARCHIVE.name
    with zipfile.ZipFile(archive, "w") as package:
        for path in (ROOT / "plugin.json", module, ROOT / "NOTICE.txt"):
            info = zipfile.ZipInfo(path.name)
            info.external_attr = 0o100644 << 16
            info.create_system = 3
            package.writestr(info, path.read_bytes())
    return archive


def test_plugin(folder, archive, reports):
    run("solidcraft-cli", "plugin", "check", archive)
    plugin = folder / NAME
    tests = plugin / "tests"
    tests.mkdir(parents=True)
    with zipfile.ZipFile(archive) as package:
        for name in ("plugin.json", MODULE, "NOTICE.txt"):
            (plugin / name).write_bytes(package.read(name))
    if json.loads((plugin / "plugin.json").read_bytes()) != MANIFEST:
        raise SystemExit("Archive manifest differs from source")

    def case(name, payload, **expected):
        grant = {"name": "reports", "read": True}
        if payload is not None:
            grant["from"] = name
            (tests / name).mkdir()
            (tests / name / "mesh-check.txt").write_bytes(payload)
        spec = {"entry": "refresh", "grants": {"folders": [grant]},
                "expect": {"reply": {"result": expected}, "model": {"body_count": 0}}}
        (tests / f"{name}.json").write_text(json.dumps(spec), encoding="utf-8")

    for status in ("ready", "failed", "needs_review", "error"):
        case(status, f'MESH-CHECK/1\n{status}\nA "plate".stl\nLocal | Mesh 0123\n'.encode(),
             status=status, file='A "plate".stl', summary="Local | Mesh 0123")
    case("missing", None, status="unavailable")
    case("truncated", b"MESH-CHECK/1\nready\nplate.stl\n", status="unavailable")
    case("unsupported", b"MESH-CHECK/2\nready\npart.stl\nOK\n", status="unavailable")
    case("malformed", b"MESH-CHECK/1\nready\npart.stl\nOK\nextra\n", status="unavailable")
    case("control", b"MESH-CHECK/1\nready\npart.stl\n\x00\n", status="unavailable")
    case("oversize", b"MESH-CHECK/1\nready\npart.stl\n" + b"x"*513 + b"\n", status="unavailable")
    for index, report in enumerate(reports):
        raw = report.read_bytes()
        header, status, file, summary = raw.decode("ascii").splitlines()
        if header != "MESH-CHECK/1" or status not in ("ready", "failed", "needs_review", "error"):
            raise SystemExit(f"Unexpected snapshot in {report}")
        case(f"desktop-{index}", raw, status=status, file=file, summary=summary)
    run("solidcraft-cli", "plugin", "test", plugin, "--require-cases")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", type=Path, metavar="PLUGIN.WIT", help="Rebuild before testing")
    parser.add_argument("--report", action="append", type=Path, default=[],
                        help="Also run a mesh-repair-view mesh-check.txt fixture")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as scratch:
        folder = Path(scratch)
        archive = build(folder, args.build) if args.build else ARCHIVE
        test_plugin(folder, archive, args.report)
        if args.build:
            shutil.copyfile(archive, ARCHIVE)
    print(hashlib.sha256(ARCHIVE.read_bytes()).hexdigest(), ARCHIVE.name)


if __name__ == "__main__":
    main()
