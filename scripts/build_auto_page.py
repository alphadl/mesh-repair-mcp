"""Build the bilingual Auto downloads and real example reports in a new folder."""

import argparse
import base64
from hashlib import sha256
import html
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import quote
import zipfile

import numpy as np

from agentic_mesh import __version__
from agentic_mesh.plate_demo import CONTRACT, plate, write_stl
from mesh_repair_advanced.auto_repair import auto_repair
from build_launchers import build as launchers, release_version
from build_mcpb import build as bundle

ROOT = Path(__file__).resolve().parents[1]


def samples(out):
    with TemporaryDirectory() as temp:
        root = Path(temp)
        model = plate()
        # Reverse a patch and duplicate a face in an otherwise correct part.
        model[2::12] = model[2::12, ::-1]
        write_stl(root / "bracket.stl", np.concatenate([model, model[:1]]))
        write_stl(root / "offset.stl", plate(dx=0.5))
        (root / "drawing.json").write_text(
            json.dumps(CONTRACT, indent=2) + "\n", encoding="utf-8"
        )
        with zipfile.ZipFile(out / "sample-parts.zip", "x") as archive:
            for file in sorted(root.iterdir()):
                archive.writestr(
                    zipfile.ZipInfo(file.name),
                    file.read_bytes(),
                    compress_type=zipfile.ZIP_DEFLATED,
                )
        for name in ("bracket", "offset"):
            for language in ("en", "zh"):
                result = auto_repair(
                    root / (name + ".stl"), acceptance=CONTRACT, language=language
                )
                if name == "bracket":
                    if not result["export_verified"] or result["status"] != "ready":
                        raise ValueError(result["reason"])
                elif (
                    result["output_path"]
                    or "holes" not in result["after"]["failed_checks"]
                ):
                    raise ValueError("Expected blocked hole spacing")
                report = Path(result["report_path"]).read_text(encoding="utf-8")
                if str(root) in report or str(root.resolve()) in report:
                    raise ValueError("Unexpected local path in report")
                changes = result["face_changes"]
                if changes and changes["csv_path"]:
                    csv_name = f"{name}-faces.csv"
                    (out / csv_name).write_bytes(Path(changes["csv_path"]).read_bytes())
                    report = report.replace('href="face_changes.csv"', f'href="{csv_name}"')
                (out / f"{name}-{language}.html").write_text(report, encoding="utf-8")


def collar(out):
    case = ROOT / "examples/meshes/repair-gallery/missing-collar"
    with TemporaryDirectory() as temp:
        for lang in ("en", "zh"):
            data = auto_repair(
                case / "before.obj", reference_path=case / "after.obj",
                output_dir=Path(temp) / lang, restore_missing=True, language=lang,
                acceptance={"expected_genus": 1, "expected_components": 1},
            )
            if not (data["export_verified"] and data["restoration"]["restored_faces"] == 96
                    and data["reference"]["readback_coverage"] == "exact_oriented_triangles"
                    and data["face_changes"]["removed_faces"] == 0):
                raise ValueError("Reference restoration failed")
            report = Path(data["report_path"]).read_text(encoding="utf-8")
            if str(case) in report or temp in report:
                raise ValueError("Unexpected local path in report")
            (out / "collar-faces.csv").write_bytes(Path(data["face_changes"]["csv_path"]).read_bytes())
            report = report.replace('href="face_changes.csv"', 'href="collar-faces.csv"')
            (out / f"collar-{lang}.html").write_text(report, encoding="utf-8")


def build(out):
    plugin = ROOT / "plugins/mesh-repair-auto/.mcp.json"
    config = json.loads(plugin.read_text(encoding="utf-8"))["mcpServers"][
        "mesh-repair-auto"
    ]
    version = release_version()
    if __version__ != version:
        raise ValueError("Build the reports with the package version in server.json.")
    if config != {
        "command": "uvx",
        "args": [
            f"mesh-repair-mcp@{version}",
            "--auto",
            "--workspace",
            "~/.mesh-repair-workspace",
        ],
    }:
        raise ValueError("The Auto plugin must use the release pinned in server.json.")
    launchers(out)
    bundle(out / "mesh-repair-auto.mcpb", auto=True)
    samples(out)
    collar(out)

    def encode(obj):
        return json.dumps(obj, separators=(",", ":"))

    cursor = quote(base64.b64encode(encode(config).encode()).decode(), safe="")
    vscode = quote(
        encode({"name": "mesh-repair-auto", "type": "stdio", **config}), safe=""
    )
    template = (ROOT / "docs/auto/index.html").read_text(encoding="utf-8")
    replacements = {
        "VERSION": version,
        "SOURCE": f"mesh-repair-mcp=={version}",
        "CURSOR": "cursor://anysphere.cursor-deeplink/mcp/install?name=mesh-repair-auto&config="
        + cursor,
        "VSCODE": "vscode:mcp/install?" + vscode,
        "CONFIG": json.dumps(config, indent=2),
    }
    for key, value in replacements.items():
        template = template.replace("@" + key + "@", html.escape(value))
    (out / "index.html").write_text(template, encoding="utf-8")
    files = sorted(f for f in out.iterdir() if f.is_file())
    (out / "SHA256SUMS").write_text(
        "".join(
            sha256(f.read_bytes()).hexdigest() + "  " + f.name + "\n" for f in files
        ),
        encoding="ascii",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    build(parser.parse_args().directory)
