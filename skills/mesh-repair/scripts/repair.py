# /// script
# requires-python = ">=3.10"
# dependencies = ["mesh-repair-mcp==0.14.2", "Pillow>=11.2"]
# ///
"""One local entry point for conservative Auto checks and portable result cards."""
import argparse
import base64
import hashlib
import io
import json
from pathlib import Path
import re
import sys

from agentic_mesh.interfaces import main as cli
from mesh_repair_advanced.auto_repair import _local_path

CODES = {"ready": 0, "failed": 1, "needs_review": 3}
METRICS = (
    ("Triangles", "num_faces", "faces"),
    ("Boundary edges", "boundary_edges", "boundary"),
    ("Non-manifold edges", "non_manifold_edges", "nonmanifold"),
    ("Duplicate faces", "duplicate_faces", "duplicates"),
    ("Degenerate faces", "degenerate_faces", "degenerate"),
    ("Components", "num_components", None),
    ("Inward shells", "inward_components", None),
)


def count(value):
    if type(value) is not int or not 0 <= value <= 10**12:
        raise ValueError("Invalid metric")
    return value


def _strict_evidence(checks, target, digest):
    """Check the recorded verification target without reading any referenced file."""
    links = checks["vertex_links"]
    intersections = checks["self_intersections"]
    if (checks["status"] != "ready" or checks["target"] != target
            or not re.fullmatch("[0-9a-f]{64}", digest) or checks["sha256"] != digest
            or links["status"] != "pass" or count(links["non_manifold_vertices"])
            or intersections["status"] != "pass" or intersections["search_complete"] is not True
            or intersections["coverage"] != "complete_float" or count(intersections["violation_count"])
            or count(intersections["violation_count_at_least"]) or count(intersections["uncertain_pairs"])):
        raise ValueError("Missing strict GLB evidence")


def _pair_summary(data, auto):
    """A geometry copy has its own readback. delivery_status belongs to the input."""
    pair = data["geometry_copy"]
    original = data["delivery_status"]
    if (original not in ("needs_review", "failed") or data["strict"] or data["review"]
            or data["candidate"] is not None or pair["scope"] != "closed_geometry_copy"):
        raise ValueError("Conflicting GLB copy modes")
    status = pair["status"]
    notes = [f"The original {original.replace('_', ' ')}. The verdict above applies to the requested pair."]
    # A geometry check alone cannot clear a pair with broken texture declarations.
    if status == "ready" and count(pair["render"]["image_mime_mismatches"]):
        status = "needs_review"
        notes.append("Review the embedded image types before using the render copy.")
    ready = status == "ready"
    if auto:
        if (data["status"] != status or data["export_verified"] is not ready
                or data["mode"] != "repair" or data["scope"] != "closed_geometry_copy"):
            raise ValueError("Inconsistent Auto pair verdict")
        for name, key in (("geometry", "output"), ("render", "render")):
            for suffix in ("_path", "_sha256"):
                if data[key + suffix] != (pair[name + suffix] if ready else None):
                    raise ValueError("Inconsistent Auto pair output")
    if not ready:
        # Failed staging can include readback statistics or a render-only file.
        # Neither represents a delivered geometry copy.
        return status, "Pair withheld", None, notes

    readback, render = pair["readback"], pair["render"]
    _strict_evidence(pair["verification"], "geometry_copy", pair["geometry_sha256"])
    for view in ("indexed", "positions"):
        topology = readback[view]
        if (not count(topology["faces"]) or topology["faces"] != count(data["indexed"]["faces"])
                or topology["vertex_links"]["status"] != "complete"
                or any(count(topology[k]) for k in ("boundary", "nonmanifold", "nonmanifold_vertices",
                                                    "duplicates", "degenerate", "winding"))):
            raise ValueError("Unverified geometry readback")
    if (pair["blockers"] != [] or pair.get("review_geometry_path") or pair.get("review_render_path")
            or not all(isinstance(pair[k], str) and pair[k] for k in ("geometry_path", "render_path"))
            or pair["geometry_path"] == pair["render_path"]
            or not re.fullmatch("[0-9a-f]{64}", pair["render_sha256"])
            or readback["oriented_corners_equal"] is not True
            or not all(render[k] is True for k in ("manifold_extension", "texture_bytes_equal",
                                                   "materials_equal", "render_indices_equal"))):
        raise ValueError("Incomplete GLB pair evidence")
    adjustment = pair.get("untangle", {})
    if adjustment.get("status") == "repaired":
        if (adjustment["metrics"]["passes"] is not True or adjustment["cgal_clear"] is not True
                or render["position_changed"] is not True
                or render["non_position_attributes_equal"] is not True):
            raise ValueError("Missing local repair evidence")
    elif (adjustment.get("status", "not_needed") != "not_needed"
          or render.get("position_changed") or render["attributes_equal"] is not True):
        raise ValueError("Inconsistent GLB attribute evidence")
    return status, "Pair rechecked", readback["indexed"], notes


def _glb_summary(data):
    if type(data["strict"]) is not bool or type(data["review"]) is not bool:
        raise ValueError("Invalid GLB check mode")
    auto = any(k in data for k in ("glb_status", "export_verified", "output_path", "glb_scope", "mode"))
    if "geometry_copy" in data:
        status, outcome, after, notes = _pair_summary(data, auto)
        scope = "GLB / geometry and render"
    else:
        status = data["delivery_status"]
        candidate = data.get("candidate")
        after = candidate["readback"]["indexed"] if candidate else None
        if status == "ready":
            if not data["strict"] or data["review"] or not data.get("verification"):
                raise ValueError("Missing strict GLB evidence")
            if candidate is not None and (not after or not candidate["path"]):
                raise ValueError("Missing verified candidate")
            target = "candidate" if candidate else "source"
            digest = candidate["sha256"] if candidate else data["source_sha256"]
            _strict_evidence(data["verification"], target, digest)
        if auto:
            verified = bool(candidate and status == "ready")
            if (data["status"] != status or data["export_verified"] is not verified
                    or data["scope"] != "closed_indexed_geometry" or not data["strict"]
                    or data["output_path"] != (candidate["path"] if verified else None)
                    or data["output_sha256"] != (candidate["sha256"] if verified else None)):
                raise ValueError("Inconsistent Auto geometry verdict")
        scope = "GLB / strict geometry" if data["strict"] else "GLB / index review only"
        outcome = "Source only"
        if candidate:
            outcome = "Copy rechecked" if status == "ready" else "Review copy only"
        notes = []
        if not data["strict"]:
            notes.append("No strict clearance. Check vertex links and intersections.")
        if candidate and candidate.get("residual_risks"):
            notes.append(f"Residual warnings: {len(candidate['residual_risks'])}.")
    notes.append("Appearance, design intent and printability remain unchecked.")
    return status, scope, outcome, after, notes


def summary(data):
    """Allow only bounded numbers and fixed labels into shareable output."""
    if not isinstance(data, dict):
        raise ValueError("Expected a report object")
    glb = "indexed" in data
    verified = False
    if glb:
        before = data["indexed"]
        try:
            status, scope, outcome, after, notes = _glb_summary(data)
        except (KeyError, TypeError, AttributeError) as exc:
            raise ValueError("Malformed GLB evidence") from exc
    else:
        before = data["before"]["topology"]
        after = data["after"]["topology"] if data.get("after") else None
        status = data["status"]
        verified = bool(data.get("output_path") and data["export_verified"] is True)
        if verified and (status != "ready" or not after):
            raise ValueError("Inconsistent export evidence")
        if status == "ready" and after and not verified:
            raise ValueError("No verified export")
        outcome = ("Saved copy rechecked" if verified else
                   "Inspection only" if data["mode"] == "inspect" else
                   "Original passed" if data["reason"] == "already_ready" else "Copy withheld")
        scope = "Surface" if data["profile"] == "surface" else "Solid"
        scope += " / geometry only" if data["scope"] == "geometry_only" else " / declared checks"
        notes = ["Only supplied requirements were checked. Manufacturing fit is unverified."]
        if data.get("restoration"):
            n = count(data["restoration"]["restored_faces"])
            notes.insert(0, f"{n:,} faces added using a matching reference.")
        report = data.get("after") or data["before"]
        for key, label in (("failed_checks", "Failed"), ("unknown_checks", "Unresolved")):
            if report.get(key):
                notes.append(f"{label} checks: {len(report[key])}.")
    if status not in CODES:
        raise ValueError("Unknown verdict")
    rows = []
    for label, normal, binary in METRICS:
        key = binary if glb else normal
        if key and key in before:
            rows.append((label, count(before[key]), count(after[key]) if after else None))
    if not rows:
        raise ValueError("Missing topology measurements")
    if status != "ready":
        notes.insert(0, "Do not release. Review the full local report.")
    right = "Input only" if not after else "Copy" if glb or verified else "Withheld"
    if glb and after and "geometry_copy" in data:
        right = "Geometry copy"
    return status, scope, outcome, right, rows, notes


def previews(data, directory, source):
    """Only fresh results can supply images. Never follow paths from imported JSON."""
    from PIL import Image
    if "indexed" in data:
        from mesh_repair_advanced._report_views import projections
        from mesh_repair_advanced.glb import _read, indexed_scene, parse
        from mesh_repair_advanced.models import MeshData

        def geometry(path, digest):
            raw = _read(path)
            if hashlib.sha256(raw).hexdigest() != digest:
                raise ValueError("GLB changed before preview")
            return MeshData(*indexed_scene(parse(raw)))

        first = geometry(source, data["source_sha256"])
        copy = data.get("candidate")
        last = geometry(directory / "candidate.glb", copy["sha256"]) if copy else None
        if "geometry_copy" in data and data["export_verified"]:
            last = geometry(directory / "geometry.glb", data["output_sha256"])
        uris = [uri.split(",", 1)[1] for uri, _ in projections(first, last)[0]]
    else:
        html = (directory / "report.html").read_text(encoding="utf-8")
        uris = re.findall(r'<img class=angle [^>]*src="data:image/png;base64,([A-Za-z0-9+/=]+)"', html)
    result = []
    for uri in uris:
        with Image.open(io.BytesIO(base64.b64decode(uri, validate=True)), formats=["PNG"]) as image:
            result.append(image.convert("RGB"))
    return result


def artwork(record, pictures):
    from PIL import Image, ImageDraw, ImageFont
    status, scope, outcome, right, rows, notes = record
    color = {"ready": "#006a60", "failed": "#aa381b", "needs_review": "#865100"}[status]
    ink, muted, teal = "#102e3b", "#476472", "#006e62"
    changed = sorted(rows, key=lambda r: r[2] is None or r[1] == r[2])
    compare = right != "Input only"

    def draw_card(active=None):
        im = Image.new("RGB", (1200, 630), "#f3f7f8")
        pen = ImageDraw.Draw(im)
        def text(x, y, value, size, fill=ink, anchor="lt", width=1100):
            while size > 14:
                font = ImageFont.load_default(size=size)
                if pen.textlength(value, font=font) <= width:
                    break
                size -= 1
            pen.text((x, y), value, font=font, fill=fill, anchor=anchor)

        pen.rectangle((0, 0, 1200, 8), fill=color)
        text(44, 36, "MESH REPAIR MCP     /     " + scope.upper(), 22, teal)
        text(44, 84, outcome, 46)
        text(1156, 88, status.replace("_", " ").upper(), 34, color, "rt")
        for i, label in enumerate(("Input", right) if compare else ("Input",)):
            w = 545 if compare else 1112
            x = 44 + 567*i
            selected = active is None or active == i
            pen.rounded_rectangle((x, 155, x+w, 415), 18, fill="white",
                                  outline=teal if selected else "#dce6e8", width=3)
            text(x+20, 175, label.upper(), 20, teal if selected else muted)
            if pictures:
                pic = pictures[i].copy()
                pic.thumbnail((w-48, 204))
                im.paste(pic, (x+(w-pic.width)//2, 200+(206-pic.height)//2))
            else:
                row = changed[0]
                text(x+w//2, 245, f"{row[i+1]:,}", 60, ink, "mt", w-35)
                text(x+w//2, 332, row[0], 22, muted, "mt")
            if not selected:
                box = (x+5, 198, x+w-5, 399)
                tile = im.crop(box)
                im.paste(Image.blend(tile, Image.new("RGB", tile.size, "white"), .76), box)
        for j, (label, a, b) in enumerate(changed[:3]):
            x = 46+j*373
            text(x, 444, label, 22, muted)
            values = f"{a:,}" if b is None else f"{a:,}   to   {b:,}"
            text(x, 482, values, 32, ink, width=350)
        text(44, 545, notes[0], 22, color)
        text(44, 588, "Geometry preview may be sampled. No print or manufacturing certification.", 18, muted)
        text(1156, 588, "liamding.cc/mesh-repair-mcp", 18, teal, "rt")
        return im

    png, gif = io.BytesIO(), io.BytesIO()
    card = draw_card()
    card.save(png, "PNG")
    if compare:
        frames = [draw_card(0), draw_card(1)]
    else:
        detail = card.copy()
        ImageDraw.Draw(detail).rounded_rectangle((28, 431, 1168, 528), 13, outline=teal, width=4)
        frames = [card, detail]
    frames[0].save(gif, "GIF", save_all=True, append_images=frames[1:], duration=1350, loop=0)
    return png.getvalue(), gif.getvalue()


def exports(data, directory, source=None):
    record = summary(data)
    status, scope, outcome, right, rows, notes = record
    pictures = previews(data, directory, source) if source else []
    if source and len(pictures) != (1 if right == "Input only" else 2):
        raise ValueError("Preview count differs from report")
    png, gif = artwork(record, pictures)
    lines = [f"**Mesh Repair MCP | {status}**", "", f"{scope} · {outcome}", "",
             f"| Measurement | Input | {right if right != 'Input only' else 'No copy'} |",
             "| --- | ---: | ---: |"]
    for label, a, b in rows:
        lines.append(f"| {label} | {a:,} | {format(b, ',') if b is not None else '-'} |")
    lines.extend(["", *("- " + note for note in notes), "", "https://liamding.cc/mesh-repair-mcp/", ""])
    md = "\n".join(lines)

    def url(kind, raw):
        return "data:" + kind + ";base64," + base64.b64encode(raw).decode("ascii")

    image, animation = url("image/png", png), url("image/gif", gif)
    copy_script = """document.querySelector('button').onclick = async function () {
  const text = document.querySelector('textarea')
  text.select()
  try {
    await navigator.clipboard.writeText(text.value)
    this.textContent = 'Copied'
  } catch {
    this.textContent = 'Selected: press Ctrl+C or Cmd+C'
  }
}"""
    digest = base64.b64encode(hashlib.sha256(copy_script.encode()).digest()).decode()
    html = f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'sha256-{digest}'; img-src data:; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>Mesh Repair MCP | {status}</title>
<style>
body{{margin:3vw auto;padding:0 4vw;max-width:940px;font:17px/1.6 system-ui;color:#102e3b}}
img,textarea{{width:100%;border-radius:12px;box-sizing:border-box}}
button{{font:inherit;background:white;border:1px solid #abc;border-radius:8px;padding:4px 16px;margin:12px 0;cursor:pointer}}
a,summary{{color:#00675c;cursor:pointer;font-weight:650;margin-right:20px}}
textarea{{padding:14px;border:1px solid #abc;font-size:15px}}
h1{{font-size:clamp(23px,4vw,36px)}}details{{margin:20px 0}}
</style><main><h1>{outcome} · {status.replace('_',' ')}</h1>
<img alt="{scope} comparison" src="{image}">
<p>{' '.join(notes)}</p>
<a download="mesh-check.png" href="{image}">Save PNG</a>
<a download="mesh-check.gif" href="{animation}">Save GIF</a>
<a download="mesh-check.md" href="{url('text/plain', md.encode())}">Save Markdown</a>
<details><summary>Play comparison</summary><img alt="Alternating highlights" src="{animation}"></details>
<details open><summary>Markdown summary</summary><button type="button">Copy Markdown</button><textarea aria-label="Markdown summary" rows="14" readonly>{md}</textarea></details>
<p>Review before sharing. {'The preview reveals the shape and may be sampled.' if pictures else 'Counts only. No geometry included.'}
Keep the full local report for evidence.</p></main><script>{copy_script}</script></html>"""
    folder = directory / "share"
    folder.mkdir(exist_ok=False)
    for name, content in (("index.html", html.encode()), ("mesh-check.md", md.encode()),
                          ("mesh-check.png", png), ("mesh-check.gif", gif)):
        with (folder / name).open("xb") as stream:
            stream.write(content)
    return folder


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("input", type=Path)
    p.add_argument("--out-dir", type=Path)
    p.add_argument("--contract", type=Path)
    p.add_argument("--reference", type=Path)
    p.add_argument("--profile", choices=["solid", "surface"])
    p.add_argument("--lang", choices=["en", "zh"], default="en")
    p.add_argument("--restore-missing", action="store_true")
    p.add_argument("--inspect-only", action="store_true")
    p.add_argument("--geometry-copy", action="store_true",
                   help="Static GLB only. Reconstruct exact seams on a separate geometry copy")
    p.add_argument("--metrics-only", action="store_true")
    p.add_argument("--from-report", action="store_true", help="Export counts from an existing report.json")
    args = p.parse_args(argv)
    source = _local_path(args.input)
    if args.from_report:
        if (args.out_dir or args.contract or args.reference or args.profile or args.restore_missing
                or args.inspect_only or args.geometry_copy):
            p.error("Report mode takes only report.json")
        directory = source.parent
        data = json.loads(source.read_text(encoding="utf-8"))
        source = None
        code = CODES[summary(data)[0]]
    else:
        directory = _local_path(args.out_dir or source.with_name(source.stem + "-review"))
        if directory.exists() or directory.is_symlink():
            p.error("Choose a new --out-dir")
        command = ["auto", str(source), "--out-dir", str(directory), "--lang", args.lang]
        for key in ("contract", "profile", "reference"):
            value = getattr(args, key)
            if value is not None:
                command.append("--" + key + "=" + str(value))
        if args.inspect_only:
            command.append("--inspect-only")
        if args.restore_missing:
            command.append("--restore-missing")
        if args.geometry_copy:
            command.append("--geometry-copy")
        code = cli(command)
        if code not in CODES.values() or not (directory / "report.json").is_file():
            return code
        data = json.loads((directory / "report.json").read_text(encoding="utf-8"))
        if code != CODES[summary(data)[0]]:
            raise ValueError("Verdict changed before export")
    folder = exports(data, directory, None if args.metrics_only else source)
    print("Local share files:", folder / "index.html")
    return code


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError, KeyError, TypeError, RuntimeError) as exc:
        print(f"Card generation stopped: {exc}", file=sys.stderr)
        sys.exit(2)
