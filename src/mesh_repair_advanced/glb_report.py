"""Self-contained GLB review sheet with bounded orthographic overlays."""

from html import escape

import numpy as np


def _projection(preview, axes):
    values = np.vstack([v.reshape(-1, 3) for v in preview.values()])[:, axes]
    low = values.min(axis=0)
    extent = values.max(axis=0) - low
    scale = 250 / max(extent.max(), 1e-100)
    svg = ['<svg viewBox="0 0 300 300" aria-hidden="true">']
    for name, color, width in [
        ("context", "#a3bac0", 0.45),
        ("boundary", "#007378", 1.4),
        ("indexed", "#a13b95", 2.8),
        ("hazard", "#d84613", 1.8),
    ]:
        paths = []
        for points in (preview[name][:, :, axes] - low - extent / 2) * scale * [
            1,
            -1,
        ] + 150:
            paths.append(
                "M"
                + " ".join(f"{x:.1f},{y:.1f}" for x, y in points)
                + ("Z" if name == "context" else "")
            )
        svg.append(
            f'<path fill="none" stroke="{color}" stroke-width="{width}" d="{"".join(paths)}"/>'
        )
    return "".join(svg) + "</svg>"


def render(report, preview, lang):
    def tr(en, zh):
        return zh if lang == "zh" else en

    title = tr("Static GLB inspection", "静态 GLB 检查")
    status = report["status"]
    attrs = report["attributes"]
    seams = report["seams"]
    rows = []
    review = report.get("review", False)
    copy = report["candidate"] if review else None
    comparison = []
    for key, en, zh in (
        ("vertices", "Vertices", "顶点"),
        ("faces", "Triangles", "三角面"),
        ("boundary", "Boundary edges", "边界边"),
        ("nonmanifold", "Edges with >2 faces", "超过两面共用的边"),
        ("duplicates", "Duplicate triangles", "重复三角面"),
        ("degenerate", "Zero-area triangles", "零面积三角面"),
        ("winding", "Winding conflicts", "绕序冲突"),
    ):
        a, b = report["indexed"][key], report["positions"][key]
        rows.append(f"<tr><td>{tr(en, zh)}</td><td>{a:,}</td><td>{b:,}</td></tr>")
        if copy:
            after = copy["readback"]["indexed"][key]
            comparison.append(
                f"<tr><td>{tr(en, zh)}</td><td>{a:,}</td><td>{after:,}</td></tr>"
            )
    views = "".join(
        f"<div>{_projection(preview, axes)}{name}</div>"
        for name, axes in [("XY", [0, 1]), ("XZ", [0, 2]), ("YZ", [1, 2])]
    )
    reason = report["withheld_reason"]
    if report["candidate"]:
        c = report["candidate"]
        removed = c["removed_faces"]
        action = tr(
            f"Review candidate.glb before use. Removed {removed} faces. Readback matched the retained oriented indices, all vertex attributes, materials and embedded image bytes.",
            f"使用前请检查 candidate.glb。已移除 {removed} 个面。回读确认保留面的索引与绕序、所有顶点属性、材质和内嵌图像字节一致。",
        )
    elif reason:
        action = tr("No copy written. ", "未生成副本。") + reason
    else:
        action = tr(
            "Read-only inspection. The original was kept.", "只读检查，原始文件保留。"
        )
    if report["positions"]["nonmanifold"] > report["indexed"]["nonmanifold"]:
        action += " " + tr(
            "Avoid a position weld. It increases the number of edges shared by more than two faces.",
            "请勿按坐标直接焊接。这会增加超过两面共用的边。",
        )
    elif report["indexed"]["boundary"]:
        action += " " + tr(
            "Check split attributes, open surfaces and touching parts before filling or welding.",
            "填洞或焊接前，请检查属性拆点、开放曲面及接触部件。",
        )
    else:
        action += " " + tr(
            "Check the intended use and appearance separately.",
            "请另行检查用途与外观。",
        )
    if attrs["image_mime_mismatches"]:
        action += " " + tr(
            "Image type and file signature disagree. Check the original texture metadata.",
            "图像类型与文件签名不符，请检查原始纹理元数据。",
        )
    verification = report["verification"]
    if verification:
        target = (
            tr("Reopened copy", "回读副本")
            if verification["target"] == "candidate"
            else tr("Source", "源文件")
        )
        links = verification["vertex_links"]
        intersections = verification["self_intersections"]
        detail = (
            f'{target} · {tr("Non-manifold vertices", "非流形顶点")} '
            f'{links["non_manifold_vertices"]:,} · '
            f'{tr("Self-intersections", "自交检查")} {intersections["status"]} '
            f'({intersections["coverage"]}) · '
            f'{tr("Confirmed pairs", "已确认相交面片对")} ≥ '
            f'{intersections["violation_count_at_least"]:,}'
        )
    elif report["strict"]:
        detail = tr(
            "The initial checks blocked verification. Vertex links and self-intersections remain unchecked.",
            "未通过前置检查，未检查顶点邻域和自交。",
        )
    else:
        detail = tr(
            "Vertex links and self-intersections remain unchecked. Use --strict for closed geometry.",
            "未检查顶点邻域和自交。闭合几何验收请使用 --strict。",
        )
    gate = tr("Closed geometry", "闭合几何验收")
    changes = ""
    if review:
        gate = tr("Review only · index cleanup", "仅供审阅 · 索引清理")
        detail = tr(
            "Strict verification was not requested. A copy may still contain open edges, winding conflicts or intersections. Inspect the remaining risks before any downstream use.",
            "未执行严格验收。副本仍可能存在开放边界、绕序冲突或自交。后续使用前请复核残留风险。",
        )
    if copy:
        zero = copy["removed_zero_area"]
        repeated = copy["removed_duplicates"]
        flags = ", ".join(copy["residual_risks"]) or tr("None flagged", "未检出")
        changes = f"""<h2>{tr('Reopened copy', '回读副本')}</h2>
<p>{tr('Zero-area faces removed', '已移除零面积面')} <b>{zero:,}</b> ·
{tr('Repeated oriented faces removed', '已移除同向重复面')} <b>{repeated:,}</b></p>
<table><thead><tr><th>{tr('By index', '按索引统计')}</th><th>{tr('Source', '源文件')}</th>
<th>{tr('Copy', '副本')}</th></tr></thead><tbody>{''.join(comparison)}</tbody></table>
<p><strong>{tr('Remaining flags', '残留风险')}</strong> · <code>{escape(flags)}</code></p>
<small>candidate.glb · SHA-256　{copy['sha256']}</small>"""
    style = """body{background:#f7f8f4;color:#17343d;font:16px/1.55 system-ui,sans-serif;margin:0}
main{max-width:950px;margin:3em auto;padding:0 4vw}h1{font-size:clamp(24px,4vw,36px);overflow-wrap:anywhere;margin:5px 0}
h2{font-size:21px;margin:1.6em 0 .5em}header{border-top:4px solid #007378;padding-top:1em}
small,code{overflow-wrap:anywhere;color:#415c64}strong{color:#075d62}aside{padding:16px;background:#e1eeeb;margin:16px 0}
table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}td,th{text-align:right;padding:7px;border-bottom:1px solid #c5d3d6}th{color:white;background:#203e48}
td:first-child,th:first-child{text-align:left}section{display:flex;text-align:center;background:white}section div{width:33.33%}
svg{width:100%;display:block}span{font-weight:600}footer{margin-top:2em;border-top:1px solid #c5d3d6}
@media(max-width:600px){section{display:block}section div{width:100%}td,th{padding:5px;font-size:14px}}"""
    return f"""<!doctype html><html lang="{lang}"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{
        title
    }</title><style>{style}</style></head>
<body><main><header>{title} · {tr("Index checks", "索引检查")} <strong>{status}</strong><h1>{
        escape(report["source_name"])
    }</h1>
<small>SHA-256　{report["source_sha256"]}</small></header>
<h2>{gate} · {report["delivery_status"]}</h2>
<p>{escape(detail)}</p>
<aside>{escape(action)}</aside>
{changes}
<h2>{tr("One source, two views", "同一输入的两种视图")}</h2>
<table><thead><tr><th>{tr("Source", "源文件")}</th><th>{
        tr("Indexed", "原始索引")
    }</th><th>{tr("Exact positions", "精确坐标分组")}</th></tr></thead>
<tbody>{"".join(rows)}</tbody></table>
<p>{
        tr(
            "Grouping is a diagnostic simulation. Boundary loss alone cannot distinguish UV seams, hard edges and coincident parts.",
            "坐标分组仅用于模拟。仅凭边界消失无法区分 UV 接缝、硬边与重合部件。",
        )
    }</p>
<h2>{tr("Sampled edges in world space", "世界坐标中的抽样边")}</h2>
<section>{views}</section>
<p><span style="color:#007378">{tr("Original boundary", "原始边界")}</span> ·
<span style="color:#a13b95">{tr("Original >2 faces", "原始超过两面共边")}</span> ·
<span style="color:#bd380c">{tr("Grouped >2 faces", "分组后超过两面共边")}</span></p>
<h2>{tr("Attribute and seam evidence", "属性和接缝证据")}</h2>
<p>{attrs["nodes"]} {tr("nodes", "个节点")} · {attrs["primitives"]} {
        tr("primitives", "个图元")
    } ·
{attrs["materials"]} {tr("materials", "种材质")} · {attrs["images"]} {
        tr("images", "张图像")
    } ·
{len(attrs["uv_sets"])} {tr("UV sets", "套 UV")} · {attrs["normal_primitives"]} {
        tr("primitives with normals", "个图元含法线")
    }</p>
<p>{tr("Sampled matching boundary pairs", "同位置边界配对抽样")} {
        seams["sampled_pairs"]:,} / {seams["paired_boundaries"]:,} ·
{tr("UV split", "UV 拆点")} {seams["uv_split"]} · {tr("Normal split", "法线拆点")} {
        seams["normal_split"]
    } ·
{tr("Different materials", "跨材质")} {seams["material_split"]} · {
        tr("Different primitives", "跨图元")
    } {seams["primitive_split"]} ·
{tr("Different nodes", "跨节点")} {seams["node_split"]}</p>
<footer><p>{
        tr(
            "Rendered appearance, design intent and printability remain unchecked. See report.json for edge examples, verification limits and copy evidence.",
            "未检查渲染外观、设计意图和可打印性。边样例、验证限制和副本复验记录见 report.json。",
        )
    }</p></footer></main></body></html>"""
