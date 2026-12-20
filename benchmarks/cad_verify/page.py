"""Self-contained benchmark summary. All labels refer to measured cases."""

from html import escape


STYLE = """
*{box-sizing:border-box}
body{margin:0;background:#f5f8f8;color:#18383e;font:16px/1.55 system-ui,sans-serif}
main{max-width:1080px;margin:auto;padding:20px 4% 40px}
a{color:#006657;text-underline-offset:3px}
header,nav,.row,footer{display:flex;align-items:center;justify-content:space-between;gap:14px;flex-wrap:wrap}
header{font-weight:750;margin-bottom:20px}
.hero{padding:28px 4%;border-radius:18px;background:#10353b;color:white}
.hero p{color:#d1e9e5;max-width:74ch}
small,.note,footer{font-size:.87rem;color:#49646a}
.hero small{letter-spacing:.09em;color:#98dfc8;font-weight:650}
h1,h2,h3{letter-spacing:-.03em;line-height:1.17;margin:8px 0}
h1{font-size:clamp(2rem,5vw,3.1rem)}
h2{font-size:1.36rem}
h3{font-size:1.08rem}
nav{justify-content:flex-start;gap:10px}
nav a{font-size:.92rem;text-decoration:none;font-weight:650;color:#edf9f8;border:1px solid #729493;padding:9px 13px;border-radius:8px}
nav a:first-child{color:#113636;background:#a7ead1;border-color:#a7ead1}
nav a:hover{border-color:white;text-decoration:underline}
.panel,.score,article{background:white;border:1px solid #d2e2df;border-radius:14px;padding:20px}
.panel{margin:16px 0}
.scores,.cases{display:grid;gap:12px;margin:14px 0}
.scores{grid-template-columns:repeat(4,1fr)}
.score{padding:15px}
.score b{font-size:1.9rem;color:#006657;line-height:1.15}
.score span{display:block;font-size:.92rem;margin-top:5px}
.bar{display:grid;grid-template-columns:minmax(160px,40%) 1fr 54px;gap:12px;align-items:center;margin:9px 0;font-size:.9rem}
.bar b{text-align:right;font-variant-numeric:tabular-nums}
.track{height:12px;border-radius:6px;background:#e7eeec;overflow:hidden}
.track i{display:block;background:#568598;height:100%}
.bar:last-child{font-weight:700;color:#006657}
.cases{grid-template-columns:1fr 1fr}
article{padding:15px}
article p{font-size:.92rem;margin:0}
article p+p{margin-top:4px}
article .row{margin-bottom:10px;border-bottom:1px solid #dbe4e3;padding-bottom:8px}
svg{color:#006657;background:#e5f4f0;border-radius:6px}
code,pre{font: .85rem/1.6 ui-monospace,monospace;overflow-wrap:anywhere}
pre{padding:13px;border-radius:8px;background:#f2f6f6;white-space:pre-wrap}
.good{color:#006657}
.bad{color:#943b0a}
footer{margin-top:24px}
@media(max-width:700px){.scores{grid-template-columns:1fr 1fr}.cases{grid-template-columns:1fr}.panel{padding:15px}.bar{gap:8px;grid-template-columns:minmax(115px,48%) 1fr 48px}}
"""


def plan(faces):
    """Project actual downward-facing triangle caps in plan view."""
    caps = [face for face in faces if all(z == 0 for _, _, z in face)]
    vertices = [point for face in caps for point in face]
    x, y, _ = zip(*vertices)
    d = " ".join(
        "M" + "L".join(f"{a:.4f} {-b:.4f}" for a, b, _ in face) + "Z" for face in caps
    )
    view = f"{min(x) - 2} {-max(y) - 2} {max(x) - min(x) + 4} {max(y) - min(y) + 4}"
    return (
        f'<svg role="img" aria-label="Bottom profile" width="98" height="62" viewBox="{view}">'
        f'<path fill="currentColor" d="{d}"/></svg>'
    )


def render(report, designs):
    if __package__:
        from . import fixtures
    else:
        import fixtures
    summary = report["summary"]
    n = len(designs)
    m = len(report["cases"])
    versions = report["versions"]
    rows = {(r["design"], r["variant"]): r for r in report["cases"]}
    cards = []
    for d in designs:
        results = [rows[d.name, v] for v in fixtures.VARIANTS]
        clean, repair, wrong = results

        def mark(r, text):
            if r["success"]:
                return f'<strong class="good">{text}</strong>'
            return f'<strong class="bad">Unmet · {escape(r["auto"])}</strong>'

        checks = escape(wrong["failed_checks"] or "—")
        fault = escape(d.fault)
        cards.append(f"""
        <article><div class="row"><div><h3>{escape(d.name.replace("-", " ").title())}</h3>
        <small>{" × ".join(f"{x:g}" for x in d.dimensions)} mm</small></div>
        {plan(fixtures.triangles(d, "clean"))}</div>
        <p>Clean · {mark(clean, "Kept original")}</p>
        <p>{fixtures.defect(d)} · {mark(repair, "Restored")}</p>
        <p>{fault} · {mark(wrong, "Blocked")}</p>
        <small>Failed drawing checks · {checks}</small></article>""")
    counts = summary["off_spec_positive"]
    gates = [
        ("Paired edges", counts["edges_paired"]),
        ("Trimesh is_volume", counts["trimesh_volume"]),
        ("Geometry only", counts["geometry_only"]),
        ("+ Envelope &amp; component count", counts["envelope"]),
        ("+ Genus", counts["envelope_and_genus"]),
        ("Auto · full drawing", summary["false_acceptances"]),
    ]
    bars = "".join(
        f'<div class="bar"><span>{k}</span><div class="track"><i style="width:{v * 100 / n}%"></i></div><b>{v}/{n}</b></div>'
        for k, v in gates
        if v is not None
    )
    tasks = summary["tasks"]
    scores = [
        ("Clean parts kept", tasks["clean"]["passed"]),
        ("Damaged parts restored", tasks["repair"]["passed"]),
        ("Off-spec parts blocked", tasks["off_spec"]["passed"]),
        ("Off-spec parts accepted", summary["false_acceptances"]),
    ]
    stats = "".join(
        f'<div class="score"><b>{value}/{n}</b><span>{label}</span></div>'
        for label, value in scores
    )
    comparison = ""
    flag = ""
    if "trimesh" in versions:
        comparison = (
            f"<p>On the same {n} damaged files, the specified Trimesh cleanup also restored "
            f"<strong>{summary['trimesh_restored']}/{n}</strong> original oriented triangle sets. "
            "Both recipes are judged against clean STLs. The volume predicate above is a separate test.</p>"
        )
        flag = " --trimesh"
    packages = " ".join(f"{k}=={v}" for k, v in versions.items() if k != "python")
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="referrer" content="no-referrer">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'">
<title>CAD-Verify-Bench · Mesh Repair MCP</title><style>{STYLE}</style></head>
<body><main>
<header><a href="https://github.com/alphadl/mesh-repair-mcp">Mesh Repair MCP</a>
<a href="https://liamding.cc/mesh-repair-mcp/auto/">Try a repair →</a></header>
<div class="hero"><small>EDITION 01 &nbsp; · &nbsp; v{escape(versions["mesh-repair-mcp"])} &nbsp; · &nbsp; SYNTHETIC STL</small>
<h1>CAD-Verify-Bench</h1>
<p>Can a closed part still miss its drawing? We tested {n} designs and {m} exports.
Each design has a clean original, a corrupted mesh and a valid solid with a wrong dimension or feature.</p>
<nav><a download href="cad-verify-bench.zip">Cases, reports &amp; code ↓</a><a href="results.csv">CSV</a>
<a href="results.json">JSON</a><a href="SHA256SUMS">SHA-256</a></nav></div>
<div class="scores">{stats}</div>
<div class="panel"><h2>Which off-spec solids passed?</h2>
<p>Each bar counts the same {n} deliberately incorrect solids that passed a given gate.
These are different questions. Edge counts and volume alone carry no drawing information.</p>
<div>{bars}</div>
<p class="note">The envelope check adds XYZ extents and component count. Genus counts handles.
The full drawing includes bore geometry where specified. All model lengths use millimetres.</p>
</div>
<div class="panel"><h2>How we scored the repairs</h2>
<p>We introduced duplicate faces, reversed winding or both. A successful repair requires a saved,
reopened copy matching every original triangle and its orientation. The independent STL reader allows
different face order and cyclic corner permutations.</p>{comparison}
<p>{summary["unchanged"]}/{m} source files kept their SHA-256.
Auto needed review on {summary["review"]} and errored on {summary["errors"]}. Baseline errors · {summary["baseline_errors"]}.
Median Auto time with report generation · {summary["median_auto_ms"]} ms.</p>
<p class="note">This controlled sample covers small synthetic meshes. It cannot estimate field reliability, manufacturing readiness or an LLM's task success.</p>
</div>
<h2>Case files</h2>
<p class="note">Bottom profiles shown at independent scales. Each card reports the three outcomes. The archive contains the exact inputs and offline reports.</p>
<div class="cases">{"".join(cards)}</div>
<div class="panel"><h2>Reproduce this run</h2>
<p>Extract the archive. From its root, run in a fresh environment. This run used Python {escape(versions["python"])} on {escape(report["platform"])}.</p>
<pre>python -m pip install {escape(packages)}
python benchmarks/cad_verify/run.py --out rerun{flag}</pre>
<p class="note">Fixture manifest SHA-256<br><code>{report["manifest_sha256"]}</code></p>
<a href="https://github.com/alphadl/mesh-repair-mcp/blob/main/docs/benchmark.md">Read the evaluation protocol →</a></div>
<footer><span>CAD-Verify-Bench · Edition 01</span><a href="https://github.com/alphadl/mesh-repair-mcp/issues/new?template=cad-regression.yml">Share a minimal counterexample</a></footer>
</main></body></html>"""
