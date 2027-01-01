"""Build the offline GLB audit page. Place the original report.json beside index.html."""
import argparse
from collections import Counter, defaultdict
from html import escape
import json
from pathlib import Path
import re


STATES = {
    "ready": ("Ready", "#64e6c6"),
    "review": ("Review", "#ffb775"),
    "failed": ("Failed", "#ff839f"),
    "unsupported": ("Unsupported", "#a7bccc"),
    "error": ("Error", "#c8a9ff"),
}
ROUTES = ("closed", "seam", "untangle")
REVIEWS = ("needs_review", "format_review")
FIELDS = (
    "id", "model", "prompt", "sha256", "size", "status", "route", "blockers",
    "faces", "indexed_boundary", "grouped_boundary", "untangle", "before_pairs",
    "after_pairs", "assets",
)


def checked_rows(report):
    """Require a complete matched cohort before drawing any comparisons."""
    if report["repo"] != "3d-arena/3d-arena" or not re.fullmatch("[a-f0-9]{40}", report["revision"]):
        raise ValueError("Expected the pinned 3D Arena dataset")
    rows = sorted(report["rows"], key=lambda row: row["id"])
    if [r["id"] for r in rows] != list(range(1000)):
        raise ValueError("Expected 1,000 distinct input IDs from 000 through 999")
    models = sorted({r["model"] for r in rows}, key=str.casefold)
    prompts = list(dict.fromkeys(r["prompt"] for r in rows))
    if (len(models) != 20 or len(prompts) != 50 or
            len({(r["model"], r["prompt"]) for r in rows}) != 1000 or
            len({r["sha256"] for r in rows}) != 1000):
        raise ValueError("Expected 20 generators × 50 matched prompts with distinct input hashes")
    for stem in models + prompts:
        if not stem or stem in (".", "..") or re.search(r"[/\\\x00-\x1f]", stem):
            raise ValueError("Invalid source path")
    for row in rows:
        status = row["status"]
        valid = status in ("ready", *REVIEWS, "failed", "unsupported", "error")
        valid &= (row["route"] in ROUTES if status == "ready" else row["route"] is None)
        valid &= isinstance(row["blockers"], list) and all(isinstance(b, str) for b in row["blockers"])
        valid &= all(re.fullmatch("[a-f0-9]{64}", h) for h in (row["sha256"], *row["assets"].values()))
        if not valid:
            raise ValueError(f"Invalid outcome, blockers or hash for input {row['id']}")
    return rows, models, prompts


def outcome(row):
    return "review" if row["status"] in REVIEWS else row["status"]


def counts(rows):
    totals = Counter(outcome(r) for r in rows)
    totals.update(r["route"] for r in rows if r["route"])
    return totals


def matrix(rows, models, prompts):
    lookup = {(r["model"], r["prompt"]): outcome(r) for r in rows}
    paths = defaultdict(list)
    for y, model in enumerate(models):
        for x, prompt in enumerate(prompts):
            paths[lookup[model, prompt]].append(f"M{x*10} {y*10}h8v8h-8z")
    return "".join(
        f'<path fill="{color}" d="{"".join(paths[state])}"/>'
        for state, (_, color) in STATES.items() if paths[state]
    )


def table(rows, models):
    groups = defaultdict(list)
    for r in rows:
        groups[r["model"]].append(r)
    labels = ["Ready", "Closed", "Seam", "Untangle", "Review", "Failed"]
    labels += [k for k in ("Unsupported", "Error") if counts(rows)[k.lower()]]

    def line(title, group):
        c = counts(group)
        cells = "".join(f'<td data-label="{k}">{c[k.lower()]}</td>' for k in labels)
        return f'<tr><th scope="row">{title}</th>{cells}</tr>'

    head = "".join(f'<th scope="col">{k}</th>' for k in labels)
    body = "".join(line(f'<a href="#files">{escape(m)}</a>', groups[m]) for m in models)
    return (
        f'<thead><tr><th scope="col">Generator</th>{head}</tr></thead>'
        f'<tbody>{body}</tbody><tfoot>{line("All files", rows)}</tfoot>'
    )


def explorer_row(row, check):
    item = {k: row[k] for k in FIELDS}
    if row.get("fidelity"):
        metrics = ("max_normal_angle", "worst_normal_face", "changed_positions", "over_limit_faces")
        item["fidelity"] = {k: row["fidelity"].get(k) for k in metrics}
    if check and check["sha256"] != row["sha256"]:
        raise ValueError(f"Mismatched independent check on input {row['id']}")
    if check and "cgal_before" in check:
        item["cgal"] = [check["cgal_before"], check["cgal_after"]]
    validation = dict(row.get("validation", {}))
    if check and "source_validation" in check:
        validation["Source"] = check["source_validation"]
    if validation:
        item["validation"] = {
            name: {key: test[key] for key in ("errors", "warnings", "truncated", "codes")}
            for name, test in validation.items()
        }
    return item


def examples(data):
    """Link to the first observed example of each hold, when available."""
    cards = {}
    for r in data:
        kind = r["status"]
        if kind in cards:
            continue
        link = f'<a href="#file-{r["id"]:03}">File #{r["id"]:03} · {escape(r["model"])}</a>'
        angle = r.get("fidelity", {}).get("max_normal_angle")
        errors = r.get("validation", {}).get("render.glb", {}).get("errors")
        if (kind == "needs_review" and "fidelity_limit_exceeded" in r["blockers"]
                and r["before_pairs"] and r["after_pairs"] == 0 and angle and angle > 30):
            note = (f'Intersection pairs fell from {r["before_pairs"]} to zero. '
                    f'One face normal turned {angle:.2f}°, above the 30° limit.')
        elif kind == "format_review" and errors:
            note = (f'MCP marked the pair ready. The validator found {errors} '
                    f'error{"s" if errors != 1 else ""} in render.glb, so we held it for review.')
        else:
            continue
        cards[kind] = f'<p>{link}<br>{note}</p>'
    return '<div class="examples">' + "".join(cards.values()) + '</div>' if cards else ""


def build(report):
    rows, models, prompts = checked_rows(report)
    c = counts(rows)
    legend = "".join(
        f'<span style="--swatch:{color}"><b>{c[state]:,}</b> {label}</span>'
        for state, (label, color) in STATES.items() if c[state]
    )
    # Only the fields used by the explorer travel in the page. Escape script end tags.
    checks = {check["id"]: check for check in report.get("checks", [])}
    data = [explorer_row(r, checks.get(r["id"])) for r in rows]
    payload = json.dumps(data, separators=(",", ":"), allow_nan=False).replace("<", r"\u003c")
    revision = report["revision"]
    fmt = sum(r["status"] == "format_review" for r in rows)
    values = {
        "CSS": CSS, "JS": JS, "DATA": payload, "MATRIX": matrix(rows, models, prompts),
        "TABLE": table(rows, models), "LEGEND": legend, "VERSION": escape(report["package"]),
        "REV": revision, "SHORT": revision[:10], "READY": f"{c['ready']:,}",
        "RATE": f"{c['ready']/10:.1f}", "FORMAT": f"{fmt:,} file{'s' if fmt != 1 else ''}",
        "VALIDATOR": escape(report.get("validator", "2.0.0-dev.3.10")), "EXAMPLES": examples(data),
        **{k.upper(): f"{c[k]:,}" for k in ROUTES},
    }
    return re.sub(r"@@([A-Z]+)@@", lambda m: values[m[1]], PAGE)


PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="theme-color" content="#103743">
<title>1,000 AI-generated GLBs · Mesh Repair MCP</title>
<meta name="description" content="Browse 1,000 GLB checks across 20 generators and 50 matched prompts. Compare routes, blockers and source hashes for every file.">
<link rel="canonical" href="https://liamding.cc/mesh-repair-mcp/glb-1000/">
<style>@@CSS@@</style>
</head>
<body>
<a class="skip" href="#files">Skip to file explorer</a>
<main>
<header>
  <a class="brand" href="../">◩ Mesh Repair MCP</a>
  <nav aria-label="Sections"><a href="#generators">Generators</a><a href="#files">Files</a><a href="#method">Method</a></nav>
</header>
<section class="hero">
  <div>
    <p class="eyebrow">3D Arena · Auto @@VERSION@@</p>
    <h1>1,000 GLBs from 20 generators</h1>
    <p>Each generator used the same 50 prompts, all new to this audit.
    <strong>@@READY@@ files (@@RATE@@%)</strong> passed both the geometry and render checks. This includes @@CLOSED@@ that were already closed.</p>
    <div class="links"><a class="primary" href="#files">Explore files ↓</a>
      <a href="report.json" download>Download JSON</a></div>
  </div>
  <figure>
    <div class="row"><strong>One square per file</strong><span>20 × 50</span></div>
    <svg viewBox="0 0 498 198" aria-hidden="true" focusable="false">@@MATRIX@@</svg>
    <div class="legend">@@LEGEND@@</div>
    <figcaption>Rows follow the generator table. Each column uses one prompt across all 20 rows, in manifest order.</figcaption>
  </figure>
</section>
<section class="routes" aria-label="Three routes to ready">
  <div><h2><b>@@CLOSED@@</b> Closed</h2><p>Already closed by vertex index. Image type labels may still change.</p></div>
  <div><h2><b>@@SEAM@@</b> Seam</h2><p>Paired split edges to close the geometry copy without moving vertices.</p></div>
  <div><h2><b>@@UNTANGLE@@</b> Untangle</h2><p>Moved vertices locally to resolve intersections. This can include seam work.</p></div>
</section>
<section id="generators">
  <h2>Results by generator</h2>
  <p>Each row covers 50 files. Closed, Seam and Untangle add up to <strong>Ready</strong>.
  Select a generator to see its files.</p>
  <table>
    <caption class="sr">File counts by generator and outcome. Closed, Seam and Untangle are subsets of Ready.</caption>
    @@TABLE@@
  </table>
  <p class="note">Review includes @@FORMAT@@ flagged by format validation. Failed means the server found a failed check.
  This includes crossings outside the local solver’s limits. A file can have several blockers.</p>
</section>
<section id="files" tabindex="-1">
  <h2>File explorer</h2>
  <p>Pick one prompt to compare all 20 exports. Open a file for the source, hashes and checks.</p>
  <noscript><p>Enable JavaScript to filter files or <a href="report.json">open the full report</a>.</p></noscript>
  <div id="explorer" hidden>
    @@EXAMPLES@@
    <div class="filters">
      <label>Generator<select id="model"><option value="">All generators</option></select></label>
      <label>Matched prompt<select id="prompt"><option value="">All prompts</option></select></label>
      <label>Outcome<select id="outcome">
        <option value="">All outcomes</option><option value="ready">Ready</option>
        <option value="closed">Ready · Closed</option><option value="seam">Ready · Seam</option>
        <option value="untangle">Ready · Untangle</option><option value="review">All review</option>
        <option value="needs_review">MCP review</option><option value="format_review">Format review</option>
        <option value="failed">Failed</option><option value="unsupported">Unsupported</option>
        <option value="error">Error</option>
      </select></label>
      <label>Search files<input id="search" type="search" placeholder="ID, blocker or hash"></label>
    </div>
    <div class="row tools"><span role="status" id="count"></span><button id="reset">Clear filters</button></div>
    <div id="list"></div>
    <div class="row tools"><button id="prev">← Previous</button><button id="next">Next →</button></div>
  </div>
</section>
<section id="method">
  <h2>How to read these results</h2>
  <div class="method">
    <h3>Sample</h3>
    <p>We removed prompts from the <a href="../100-models/">original 100-file audit</a>,
    sorted the remaining shared prompts by a seeded SHA-256 hash and took the first 50.
    Each appears 20 times. These are archived outputs, with a unique SHA-256 per GLB.
    The counts describe this sample and do not rank model quality.</p>
    <h3>Run</h3>
    <p>Each original file came from <a href="https://huggingface.co/datasets/3d-arena/3d-arena/tree/@@REV@@">3D Arena at @@SHORT@@</a>.
    We checked the input hash and ran <code>mesh_auto_repair</code> on a fresh server with
    <code>untangle</code> and <code>fix_image_types</code> enabled.</p>
    <h3>Ready</h3>
    <p>We required MCP approval, matching file hashes, oriented geometry readback, valid vertex links
    and a complete floating-point search with zero violating or uncertain intersection pairs.
    We checked texture bytes, materials, render indices and non-position attributes.
    Both outputs also had to pass Khronos glTF Validator @@VALIDATOR@@ with zero errors and an untruncated report.
    Warnings were allowed. These checks do not establish printability or identical appearance.</p>
    <h3>Review</h3>
    <p>MCP can hold a file for inspection. We also held any MCP-ready pair with validator errors
    or an incomplete validator report. The explorer separates these two cases.
    A dash means the count was unavailable. Failed intersection searches can return partial counts.</p>
    <h3>Local repairs</h3>
    <p>For saved position changes we repeated the run and rechecked the files with libigl/CGAL.
    A closed geometry copy can still fail a shape limit. We allowed up to 0.1% of the bounding-box diagonal
    in displacement, 30° of face normal change and a stretch range of 0.80 to 1.25.</p>
  </div>
  <div class="links"><a href="https://github.com/alphadl/mesh-repair-mcp/tree/main/benchmarks/glb1000">Reproduce the audit ↗</a>
  <a href="report.json" download>Full report (JSON)</a></div>
</section>
<footer><a href="../">Mesh Repair MCP</a><a href="#">Back to top ↑</a></footer>
</main>
<script type="application/json" id="data" data-revision="@@REV@@">@@DATA@@</script>
<script>@@JS@@</script>
</body>
</html>
"""


CSS = """
:root{--ink:#103442;--muted:#506976;--rule:#cededf;--green:#007568;--dark:#103743;--paper:#f5f8f7}
*{box-sizing:border-box}
body{margin:0;background:var(--paper);color:var(--ink);font:16px/1.55 system-ui,-apple-system,"Segoe UI",sans-serif;font-variant-numeric:tabular-nums}
main{max-width:1160px;margin:auto;padding:0 clamp(16px,4vw,48px)}
h1,h2,h3,figure,p,dl,dd{margin:0}
h1,h2{line-height:1.13;letter-spacing:-.04em;text-wrap:balance}
h1{font-size:clamp(37px,4.3vw,54px);margin:12px 0 16px}
h2{font-size:clamp(25px,3vw,32px);margin-bottom:10px}
h3{font-size:16px}
p,dt,.tools,.note{color:var(--muted);text-wrap:pretty}
p strong{color:var(--ink)}
a,button,summary{color:var(--green);font:inherit;font-weight:650;text-underline-offset:4px;cursor:pointer}
a:hover,button:enabled:hover{color:#003c36}
:focus-visible{outline:3px solid #cb7411;outline-offset:3px}
.sr,.skip:not(:focus){position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)}
header,footer,nav,.row,.links,.legend{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}
header,footer{padding:16px 0;font-size:14px}
header{border-bottom:1px solid var(--rule)}
header a{text-decoration:none;color:var(--ink)}
.brand{font-size:17px;letter-spacing:-.02em;font-weight:750}
nav{gap:21px}
.hero{display:grid;grid-template-columns:1fr 1.06fr;align-items:center;gap:clamp(20px,4vw,58px);padding:36px 0 32px}
.eyebrow,code,.id,figure .row span{font:13px/1.55 ui-monospace,SFMono-Regular,Consolas,monospace}
.eyebrow{font-weight:700;color:var(--green);letter-spacing:.08em;text-transform:uppercase;font-size:12px}
.links{justify-content:flex-start;gap:10px 20px;font-size:14px;margin-top:20px}
.primary{background:var(--green);color:white;padding:10px 16px;border-radius:8px;text-decoration:none}
.primary:hover{background:#005b53;color:white}
figure{padding:20px 24px;border-radius:15px;background:var(--dark);color:white}
figure strong{font-size:18px;letter-spacing:-.03em}
svg{display:block;width:100%;margin:14px 0}
.legend{justify-content:flex-start;gap:4px 14px;font-size:13px}
.legend span:before{content:"";display:inline-block;width:10px;height:10px;border-radius:2px;background:var(--swatch);margin-right:6px}
figcaption{border-top:1px solid #41636c;color:#d3e4e7;margin-top:13px;padding-top:11px;font-size:13px}
.routes{display:grid;grid-template-columns:repeat(3,1fr);border-top:1px solid var(--rule);padding:22px 0 26px}
.routes div{padding:0 22px;border-left:1px solid var(--rule)}
.routes div:first-child{padding-left:0;border:0}
.routes h2{font-size:17px;letter-spacing:-.02em}
.routes b{color:var(--green);font-size:30px;margin-right:5px}
.routes p,.note,.tools,table,button,.method p{font-size:14px}
section[id]{border-block-start:1px solid var(--rule);padding:32px 0}
table{width:100%;border-spacing:0;background:white;border:1px solid var(--rule);border-radius:12px;overflow:hidden;margin:20px 0 10px}
th,td{text-align:right;padding:9px 12px;border-bottom:1px solid #e4edec}
th:first-child{text-align:left}
tr>:nth-child(2),tfoot td{font-weight:750}
tr>:nth-child(n+3):nth-child(-n+5){background:#ecf8f3;color:#226054}
thead th{font-size:13px}
tfoot tr>*{border:0;border-top:1px solid #98b0b0}
tbody tr:hover>:is(th,td){background:#e4f1ef}
.filters{display:grid;grid-template-columns:1fr 1.5fr 1fr 1fr;gap:12px;margin-top:20px}
.examples{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(300px,100%),1fr));gap:12px;margin-top:18px}
.examples p{padding:12px 16px;background:white;border-left:3px solid #ffb775;font-size:14px}
label{font-size:13px;font-weight:650;min-width:0}
select,input,button{background:white;border:1px solid #99afb6;border-radius:8px;min-height:40px;padding:6px 12px}
select,input{width:100%;display:block;font:400 16px system-ui;color:var(--ink);margin-top:5px;text-overflow:ellipsis}
button:disabled{opacity:.5;cursor:default}
.tools{margin:12px 0}
details{background:white;border:1px solid var(--rule);margin-bottom:6px;border-radius:8px;overflow-wrap:anywhere}
summary{padding:10px 14px;display:grid;grid-template-columns:auto 48px 150px 1fr auto;align-items:center;gap:8px;font-size:14px;list-style:none}
summary::-webkit-details-marker{display:none}
summary:before{content:"+";font-size:18px}
details[open]>summary:before{content:"−"}
.id{color:var(--muted)}
.stem{font-weight:450;color:var(--ink)}
.tag{background:#eaf0f6;color:#365569;border-radius:5px;padding:3px 8px;font-size:13px}
.ready{color:#00665a;background:#e0f7ed}
.needs_review,.format_review{color:#814814;background:#fff0de}
.failed{color:#91364c;background:#ffebed}
.error{color:#623999;background:#f1ebff}
dl,.method{display:grid;grid-template-columns:150px 1fr;gap:8px 20px}
dl{padding:14px;border-top:1px solid var(--rule);font-size:14px}
dl code{display:block;font-size:12px}
dd{min-width:0}
.method{max-width:880px;row-gap:20px;margin-top:24px}
footer{border-top:1px solid var(--rule)}
@media(max-width:960px){
  th,td{padding:9px 6px}
  .filters{grid-template-columns:1fr 1fr}
}
@media(max-width:830px){
  .hero,.routes,.method{grid-template-columns:1fr}
  .routes{gap:18px}
  .routes div{padding:0;border:0}
  .routes h2{margin-bottom:4px}
  .method{gap:6px}
  .method p{margin-bottom:10px}
  table,tbody,tfoot{display:block}
  thead{position:absolute;clip-path:inset(50%);width:1px;height:1px;overflow:hidden}
  tr{display:grid;grid-template-columns:repeat(4,1fr)}
  th:first-child{grid-column:1/-1;background:#e4edec;padding:8px 10px}
  td{padding:6px 0;text-align:center}
  td:before{content:attr(data-label);display:block;font-size:12px;font-weight:400}
  tfoot tr>*{border:0}
  summary{grid-template-columns:auto auto 1fr auto}
  .stem{grid-area:2/2/3/5}
}
@media(max-width:540px){
  .hero{padding-top:24px}
  figure{padding:16px}
  .filters,dl{grid-template-columns:1fr}
  dl{gap:1px}
  dd{margin-bottom:7px}
  summary{padding:10px;grid-template-columns:auto auto 1fr}
  .stem{grid-area:2/2/3/4}
  .tag{grid-column:2/4;justify-self:start}
  td:before{font-size:11px;overflow-wrap:anywhere}
}
"""


JS = r"""
'use strict';
const byId = id => document.getElementById(id);
const data = byId('data');
const rows = JSON.parse(data.textContent);
const source = 'https://huggingface.co/datasets/3d-arena/3d-arena/blob/' + data.dataset.revision + '/outputs/';
const model = byId('model'), promptSelect = byId('prompt'), outcome = byId('outcome'), search = byId('search');
const list = byId('list'), pageSize = 20;
for (const state of ['unsupported', 'error']) {
  if (!rows.some(r => r.status === state)) byId('outcome').querySelector('[value="'+state+'"]').remove();
}
const names = {ready:'Ready', needs_review:'MCP review', format_review:'Format review',
               failed:'Failed', unsupported:'Unsupported', error:'Error'};
const pretty = s => s.replaceAll('_', ' ');
const number = n => n == null ? '—' : n.toLocaleString('en-US');
const fileID = r => String(r.id).padStart(3, '0');
let offset = 0;

function element(tag, text, cls) {
  const el = document.createElement(tag);
  if (text != null) el.textContent = text;
  if (cls) el.className = cls;
  return el;
}
function link(url, title) {
  const a = element('a', title);
  a.href = url;
  return a;
}
function entry(r) {
  const details = element('details');
  details.id = 'file-' + fileID(r);
  const summary = element('summary');
  const route = r.route ? ' · ' + r.route[0].toUpperCase() + r.route.slice(1) : '';
  summary.append(element('span', '#' + fileID(r), 'id'), element('span', r.model),
    element('span', pretty(r.prompt), 'stem'), element('span', names[r.status] + route, 'tag ' + r.status));
  const facts = element('dl');
  function fact(key, value) {
    const dd = element('dd');
    dd.append(value);
    facts.append(element('dt', key), dd);
  }
  const path = encodeURIComponent(r.model) + '/' + encodeURIComponent(r.prompt) + '.glb';
  fact('Source GLB', link(source + path, r.prompt + '.glb ↗'));
  fact('Blockers', r.blockers.length ? element('code', r.blockers.join(', ')) : 'None recorded');
  fact('Input size', number(r.size) + ' bytes');
  fact('Input faces', number(r.faces));
  fact('Boundary edges', number(r.indexed_boundary) + ' by index · ' + number(r.grouped_boundary) + ' by position');
  fact('Untangle', pretty(r.untangle));
  fact('Intersection pairs', number(r.before_pairs) + ' before · ' + number(r.after_pairs) + ' after');
  if (r.cgal) fact('CGAL cross-check', number(r.cgal[0]) + ' before · ' + number(r.cgal[1]) + ' after');
  const f = r.fidelity;
  if (f && f.max_normal_angle != null) {
    const face = f.worst_normal_face == null ? '' : ' · face ' + number(f.worst_normal_face) + ' (zero-based)';
    fact('Max normal change', f.max_normal_angle.toFixed(3) + '° from the original face · 30° limit' + face);
    if (f.changed_positions != null) fact('Positions moved', number(f.changed_positions));
    if (f.over_limit_faces != null) fact('Faces over limits', number(f.over_limit_faces));
  }
  for (const [name, test] of Object.entries(r.validation || {})) {
    const result = element('div', 'Errors ' + number(test.errors) + ' · Warnings ' + number(test.warnings)
      + (test.truncated ? ' · Truncated' : ' · Complete'));
    if (test.codes.length) result.append(element('code', test.codes.join(', ')));
    fact(name + ' validation', result);
  }
  fact('Input SHA-256', element('code', r.sha256));
  for (const [name, hash] of Object.entries(r.assets)) fact(name + ' SHA-256', element('code', hash));
  fact('Share', link('#' + details.id, 'Link to file #' + fileID(r)));
  details.append(summary, facts);
  return details;
}
function matches(r) {
  const state = outcome.value;
  const review = state === 'review' && ['needs_review','format_review'].includes(r.status);
  if (state && !review && state !== r.status && state !== r.route) return false;
  if (model.value && model.value !== r.model || promptSelect.value && promptSelect.value !== r.prompt) return false;
  const query = pretty(search.value.trim().toLowerCase());
  if (!query) return true;
  if (/^#?\d{3}$/.test(query)) return fileID(r) === query.slice(-3);
  const codes = Object.values(r.validation || {}).flatMap(test => test.codes);
  const text = ['#' + fileID(r), r.model, r.prompt, ...r.blockers, ...codes, r.sha256, ...Object.values(r.assets)].join(' ');
  return pretty(text.toLowerCase()).includes(query);
}
function render() {
  const filtered = rows.filter(matches);
  const end = Math.min(offset + pageSize, filtered.length);
  byId('count').textContent = end ? (offset+1) + '–' + end + ' of ' + number(filtered.length) + ' files' : 'No files match these filters.';
  byId('prev').disabled = !offset;
  byId('next').disabled = end === filtered.length;
  list.replaceChildren(...filtered.slice(offset, end).map(entry));
}
function reset() {
  model.value = promptSelect.value = outcome.value = search.value = '';
  offset = 0;
}
function focusFiles() {
  const files = byId('files');
  files.focus({preventScroll:true});
  files.scrollIntoView();
}
function followFile() {
  if (!/^#file-\d{3}$/.test(location.hash)) return;
  reset();
  search.value = '#' + location.hash.slice(6);
  render();
  const file = byId(location.hash.slice(1));
  file.open = true;
  file.querySelector('summary').focus({preventScroll:true});
  file.scrollIntoView();
}
function clearDeepLink() {
  if (location.hash.startsWith('#file-')) history.replaceState(null, '', '#files');
}
for (const anchor of document.querySelectorAll('tbody a')) {
  const name = anchor.textContent;
  model.add(new Option(name, name));
  anchor.addEventListener('click', () => { reset(); model.value = name; render(); });
}
for (const p of new Set(rows.map(r => r.prompt))) promptSelect.add(new Option(pretty(p), p));
for (const input of [model, promptSelect, outcome, search]) {
  input.addEventListener('input', () => { clearDeepLink(); offset = 0; render(); });
}
byId('reset').onclick = () => { clearDeepLink(); reset(); render(); model.focus(); };
byId('prev').onclick = () => { offset -= pageSize; render(); focusFiles(); };
byId('next').onclick = () => { offset += pageSize; render(); focusFiles(); };
window.addEventListener('hashchange', followFile);
byId('explorer').hidden = false;
render();
followFile();
"""


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    page = build(json.loads(args.report.read_bytes()))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(page, encoding="utf-8")
