"""Recheck the six published CAD exports and build a static bilingual evidence page."""

import argparse
from hashlib import sha256
import json
from math import isclose
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from agentic_mesh import __version__
from mesh_repair_advanced.auto_repair import auto_repair
from mesh_repair_advanced.io import load_mesh
from mesh_repair_advanced.visual_report import render_report


# Only these reviewed synthetic files may enter the public archive, including
# their binary STL headers. Restoring the CAD parameter reproduced identical bytes.
_DRAWING = "66f05a9b9cb87d8c72b843991c76c3d134e8477f94049207532468499a8e76a7"
_BUILD = "b2849b3bbde8d353851bf770368f3096d6b4449584ee96a675a4fb8f3840ba37"
_SCAD = "fce3ad6ed58c118145c88c872b5bf1b53b1165a051df0982b350305dd54a4b60"
_EXPORTS = {
    "build123d-mcp": (
        "test-520",
        "https://github.com/pzfreo/build123d-mcp/pull/520",
        {
            "plate.stl": _BUILD,
            "offset.stl": "529a9a904216afec7aadba3fcb7acfe8d7c16543fe27be1324a38baae116966a",
            "restored.stl": _BUILD,
        },
    ),
    "openscad-agent": (
        "test-3",
        "https://github.com/iancanderson/openscad-agent/pull/3",
        {
            "plate_001.stl": _SCAD,
            "plate_002.stl": "fc6677ce4aa26d39e7ba94413fbe4a161b7bce7e9a09cd4f75a97f8de7461c74",
            "plate_003.stl": _SCAD,
        },
    ),
}


def _inputs(source):
    """Accept the original export folders or the extracted public ZIP."""
    original = any((source / folder).exists() for folder, _, _ in _EXPORTS.values())
    files = {}
    for folder, _, meshes in _EXPORTS.values():
        root = source / folder if original else source
        plate = "plate-check/plate.json" if original else "plate.json"
        for name, expected in {plate: _DRAWING, **meshes}.items():
            raw = (root / name).read_bytes()
            if sha256(raw).hexdigest() != expected:
                raise ValueError(f"Unrecognized input or changed drawing: {name}")
            files[Path(name).name] = raw
    return files


def _inspect(path, contract, stage):
    """Inspect an isolated copy and publish only selected measurement fields."""
    result = auto_repair(path, mode="inspect", acceptance=contract)
    before = result["before"]
    holes = before["checks"]["holes"]
    shifted = stage == 1
    expected = 40.5 if shifted else 40.0
    measured = holes["measured_spacing"]
    if (
        result["mode"] != "inspect"
        or result["status"] != ("failed" if shifted else "ready")
        or result["operations"]
        or result["output_path"] is not None
        or result["after"] is not None
        or result["acceptance"] != contract
        or before["unknown_checks"]
        or before["failed_checks"] != (["holes"] if shifted else [])
        or not before["topology"]["is_closed"]
        or holes["spacing_status"] != ("fail" if shifted else "pass")
        or not isclose(measured, expected, rel_tol=0, abs_tol=0.001)
    ):
        raise ValueError(f"Unexpected inspection result for {path.name}")
    return result, {
        "file": path.name,
        "sha256": sha256(path.read_bytes()).hexdigest(),
        "triangles": before["topology"]["num_faces"],
        "closed": True,
        "spacing_mm": measured,
        "status": result["status"],
        "failed_checks": before["failed_checks"],
    }


_STYLE = """
*{box-sizing:border-box}body{margin:auto;padding:24px 4% 48px;max-width:1080px;
background:#f2f7f6;color:#15353c;font:16px/1.55 system-ui,sans-serif}
a{color:#006759;text-underline-offset:3px}a:focus-visible{outline:3px solid #2784e0}
nav,.links,header{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}
nav{font-size:.95rem}h1,h2,p{margin:0}h1{font-size:clamp(1.7rem,4vw,2.65rem);line-height:1.17;letter-spacing:-.035em}
h2{font-size:1.2rem}p{margin-top:10px}.hero{background:#10383e;color:white;padding:30px;border-radius:18px;margin-top:20px}
.hero small{display:block;font-weight:650;letter-spacing:.09em;color:#97e0cf;margin-bottom:12px}
.hero p{color:#e2f5ef}.links{justify-content:start;margin:22px 0;gap:12px 20px}
.download{display:inline-block;color:white;background:#006759;border-radius:9px;padding:11px 16px;text-decoration:none}
section{background:white;border:1px solid #ccddda;padding:22px;border-radius:16px;margin:15px 0}
.grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;margin:14px 0 0}
.card{display:grid;gap:6px;padding:15px;background:#e9f5f0;border-radius:11px;text-decoration:none}
.card:hover span{text-decoration:underline}.card strong{font-size:1.5rem;font-variant-numeric:tabular-nums}
.card small{font-weight:600}.failed{background:#fff2e7;color:#953a00}
section p,footer{font-size:.92rem;color:#45616a}
@media(max-width:700px){.grid{grid-template-columns:1fr}.hero,section{padding:16px}
.card{grid-template-columns:1fr auto;align-items:center}.card strong{font-size:1.22rem}.card span{grid-column:1/-1}}
"""


def _page(trace, zh):
    def t(en, cn):
        return cn if zh else en

    lang = t("en", "zh")
    sections = []
    for name, (_, pr, _) in _EXPORTS.items():
        cards = []
        for i, row in enumerate(trace["exports"][name]):
            stage = t(
                ("As drawn", "Hole shifted", "CAD corrected"),
                ("符合图纸", "孔位偏移", "修正 CAD"),
            )[i]
            passed = row["status"] == "ready"
            verdict = t("Pass", "通过") if passed else t("Fail", "未通过")
            url = f"{Path(row['file']).stem}-{lang}.html"
            cards.append(
                f'<a class="card {row["status"]}" href="{url}"><small>0{i + 1} · {stage}</small>'
                f"<strong>{row['spacing_mm']:.2f} mm</strong>"
                f"<span>{verdict} · {t('Open report', '查看报告')} ↗</span></a>"
            )
        method = (
            "Session.execute → validate → export_file"
            if name == "build123d-mcp"
            else "/export-stl · OpenSCAD WASM"
        )
        sections.append(
            f'<section><header><h2>{name}</h2><a href="{pr}">{t("Proposed example", "示例提案")} #{pr.split("/")[-1]} ↗</a></header>'
            f"<p>{method} · {row['triangles']:,} {t('triangles per file', '个三角面 / 文件')}</p>"
            f'<div class="grid">{"".join(cards)}</div></section>'
        )

    title = t("Will the bolts line up?", "螺栓孔能对齐吗？")
    return f"""<!doctype html>
<html lang="{lang}"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="referrer" content="no-referrer"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title} · Mesh Repair MCP</title><style>{_STYLE}</style></head>
<body><nav><a href="../auto/?lang={lang}">Mesh Repair MCP · v{__version__}</a>
<a href="{t("zh.html", "index.html")}">{t("中文", "English")}</a></nav>
<main><div class="hero"><small>{t("TWO EXPORTERS  /  ONE DRAWING", "两条导出路径  /  同一张图纸")}</small>
<h1>{title}</h1><p>{t("All six STLs are closed. The drawing specifies 40 ± 0.05 mm between hole centers. Moving one hole by 0.50 mm takes the part 0.45 mm beyond the limit.", "六个 STL 全部闭合。图纸要求孔中心距为 40 ± 0.05 mm。将右孔平移 0.50 mm，孔距就会超出允许上限 0.45 mm。")}</p></div>
<div class="links"><a class="download" href="agent-examples.zip" download>{t("Download six STLs and drawing", "下载六个 STL 和图纸要求")} ↓</a>
<a href="trace.json">{t("Measurements", "测量记录")} · JSON</a><a href="SHA256SUMS">SHA-256</a>
<a href="https://github.com/alphadl/mesh-repair-mcp/blob/main/docs/agent-examples.md">{t("Reproduce these checks", "复现步骤")} ↗</a></div>
{"".join(sections)}</main>
<footer><p>{t("We manually ran both export workflows on one synthetic design. We restored the hole in CAD and exported again. Inspection left every STL unchanged.", "我们手动运行了两个项目的导出流程，使用同一个合成设计。第三次导出前，我们在 CAD 中恢复了孔位。验收过程未更改任何 STL。")}</p>
<p>{t("The upstream documentation proposals use v0.4.0 and await maintainer review at the time of testing. These reports recheck the exported files with", "测试时，两条上游文档提案均使用 v0.4.0，仍待维护者审核。此处使用以下版本重新检查原始导出文件")} Mesh Repair MCP v{__version__} · <code>--inspect-only</code>.</p></footer>
</body></html>"""


def build(source, out):
    if out.exists():
        raise FileExistsError("Choose a new output directory.")
    files = _inputs(source)
    trace = {
        "mesh_repair_version": __version__,
        "mode": "inspect",
        "drawing_sha256": _DRAWING,
        "exports": {},
    }
    public = {}
    with TemporaryDirectory() as temp:
        root = Path(temp).resolve()
        for agent, (_, _, names) in _EXPORTS.items():
            rows = trace["exports"][agent] = []
            for stage, name in enumerate(names):
                path = root / name
                path.write_bytes(files[name])
                data, row = _inspect(path, json.loads(files["plate.json"]), stage)
                if row["sha256"] != names[name]:
                    raise ValueError("Inspection changed the input")
                rows.append(row)
                mesh = load_mesh(path)
                for lang in ("en", "zh"):
                    page = render_report({**data, "language": lang}, mesh)
                    if str(root) in page or str(Path(temp)) in page:
                        raise ValueError("Unexpected local path in report")
                    public[f"{path.stem}-{lang}.html"] = page.encode()
    if _inputs(source) != files:
        raise ValueError("Original exports changed")
    public["trace.json"] = (
        json.dumps(trace, indent=2, allow_nan=False) + "\n"
    ).encode()
    public["index.html"] = _page(trace, False).encode()
    public["zh.html"] = _page(trace, True).encode()
    out.mkdir(parents=True, exist_ok=False)
    for name, raw in public.items():
        (out / name).write_bytes(raw)
    archive = out / "agent-examples.zip"
    with ZipFile(archive, "x") as z:
        for name, raw in sorted({**files, "trace.json": public["trace.json"]}.items()):
            z.writestr(ZipInfo(name), raw, compress_type=ZIP_DEFLATED)
    sums = "".join(
        f"{sha256(p.read_bytes()).hexdigest()}  {p.name}\n"
        for p in sorted(out.iterdir())
    )
    (out / "SHA256SUMS").write_bytes(sums.encode())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    build(args.source, args.out)
