"""Self-contained GLB review sheet with bounded orthographic overlays."""

from html import escape

import numpy as np

from ._report_help import feedback, glb_advice


def _projection(preview, axes, removed_ids, witnesses):
    geometry = [v.reshape(-1, 3) for v in preview.values()]
    geometry.extend(points for _, points in witnesses)
    values = np.vstack(geometry)[:, axes]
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
    # A zero-area face can project to a point, so mark each centroid as well.
    for source_id, triangle in zip(removed_ids, preview.get("removed", ())):
        points = (triangle[:, axes] - low - extent / 2) * scale * [1, -1] + 150
        x, y = points.mean(axis=0)
        line = " ".join(f"{a:.1f},{b:.1f}" for a, b in points)
        svg.append(
            f'<g stroke="#1749a2"><title>#{source_id}</title>'
            f'<polygon points="{line}" fill="#1749a2" fill-opacity=".12" stroke-width="1.5"/>'
            f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3" fill="#fff" stroke-width="2"/></g>'
        )
    for (a, b), world in witnesses:
        points = (world[:, axes] - low - extent / 2) * scale * [1, -1] + 150
        svg.append(
            '<g stroke="#bf123e" fill="#bf123e" stroke-width="2">'
            f"<title>#{a} × #{b}</title>"
        )
        if len(points) == 2:
            line = " ".join(f"{x:.1f},{y:.1f}" for x, y in points)
            svg.append(f'<polyline points="{line}" fill="none"/>')
        for x, y in points:
            svg.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="1.8"/>')
        svg.append("</g>")
    if "introduced" in preview:
        markers = (
            ("resolved", "#137553", 5.5),
            ("persistent", "#865000", 4.2),
            ("introduced", "#bd1733", 3.0),
        )
    else:
        # Show only what was actually checked when a view is unavailable.
        markers = (("indexed_vertices", "#5424ad", 5.6),
                   ("positions_vertices", "#a62c00", 3.0))
    for key, color, radius in markers:
        points = (preview[key][:, axes] - low - extent / 2) * scale * [1, -1] + 150
        for x, y in points:
            svg.append(
                f'<circle class="{key}" cx="{x:.1f}" cy="{y:.1f}" r="{radius}" '
                f'stroke="{color}" stroke-width="1.7" fill="none"/>'
            )
    return "".join(svg) + "</svg>"


def _face_table(data, tr):
    reasons = {
        "zero_area": tr("Zero area", "零面积"),
        "repeated_index": tr("Repeated index", "顶点索引重复"),
        "duplicate": tr("Same-winding duplicate", "同向重复面"),
    }
    rows = []
    for change in data["rows"]:
        vertices = ", ".join(map(str, change["vertex_ids"]))
        source = change["retained_source_face_id"]
        target = change["retained_candidate_face_id"]
        survivor = "—" if source is None else f"#{source} → #{target}"
        rows.append(
            f"<tr><td>#{change['source_face_id']}</td><td>{vertices}</td>"
            f"<td>{reasons[change['reason']]}</td><td>{survivor}</td></tr>"
        )
    heading = tr("Removed faces", "已移除的面")
    note = tr(
        "IDs start at zero within this primitive. A duplicate points to its surviving original and the corresponding face in the reopened copy.",
        "面编号从 0 开始，仅适用于此图元。重复面一栏列出保留的原面编号和回读副本中对应的面编号。",
    )
    count = f"{len(rows):,} / {data['removed_faces']:,}"
    link = ""
    if data["truncated"]:
        link = (
            '<p><a href="face_changes.csv" download>'
            + tr("Download all removals (CSV)", "下载完整移除记录（CSV）")
            + f"</a></p><small>CSV · SHA-256　{data['csv_sha256']}</small>"
        )
    return f"""<h2>{heading} · {count}</h2>
<p>{tr("Node", "节点")} {data["node_id"]} · {tr("Mesh", "网格")} {data["mesh_id"]} ·
{tr("Primitive", "图元")} {data["primitive_id"]} · {tr("Triangles", "三角面")} {data["source_faces"]:,} → {data["candidate_faces"]:,}</p>
<p><strong>{tr("Moved vertices", "移动顶点数")} {data["moved_vertices"]} ·
{tr("Max displacement", "最大位移")} {data["max_displacement"]:g} ·
{tr("Added faces", "新增面数")} {data["added_faces"]}</strong></p>
<p>{note}</p>
<div class="faces"><table><thead><tr>
<th>{tr("Removed ID", "移除的原面")}</th><th>{tr("Vertex IDs", "顶点索引")}</th>
<th>{tr("Reason", "原因")}</th><th>{tr("Survivor · source → copy", "保留面 · 原件 → 副本")}</th>
</tr></thead><tbody>{"".join(rows)}</tbody></table></div>{link}"""


def _intersection_evidence(checks, tr):
    """Display the search limits separately from the sampled pair evidence."""
    reasons = {
        "broadphase_budget": tr("Pair search limit", "候选面搜索达到上限"),
        "narrowphase_budget": tr("Clipping limit", "三角形裁剪达到上限"),
        "query_error": tr("Spatial query error", "空间查询出错"),
        "numerical_resolution": tr("Insufficient precision", "数值精度不足"),
        "ambiguous_contacts": tr("Ambiguous contacts", "接触情况不确定"),
        "degenerate_faces": tr("Degenerate faces", "存在退化面"),
    }
    limits = ", ".join(
        reasons.get(key, escape(key)) for key in checks["coverage_reasons"]
    )
    evidence = f"""<p>{tr("Pairs examined", "初筛面片对")} {checks["broadphase_pairs_examined"]:,} ·
{tr("Clipping tests", "裁剪检测")} {checks["tested_pairs"]:,} ·
{tr("Uncertain pairs", "不确定面片对")} {checks["uncertain_pairs"]:,} ·
{tr("Tolerance", "容差")} {checks["tolerance"]:.4g}</p>"""
    if limits:
        evidence += (
            f"<p><strong>{tr('Limited coverage', '覆盖有限')}</strong> · {limits}</p>"
        )
    if not checks["pairs"]:
        return evidence

    rows = []
    for pair in checks["pairs"][:8]:
        left, right = pair["faces"]
        a, b = (", ".join(map(str, ids)) for ids in pair["vertex_indices"])
        status = (
            tr("Confirmed", "已确认")
            if pair["violation"]
            else tr("Uncertain", "不确定")
        )
        points = "<br>".join(
            ", ".join(f"{value:.7g}" for value in point)
            for point in pair["intersection_points"]
        )
        rows.append(
            f"<tr><td>{status}<br><code>{escape(pair['relation'])}</code></td>"
            f"<td>#{left}<br>#{right}</td><td>{a}<br>{b}</td>"
            f"<td>{points or '—'}</td></tr>"
        )
    return (
        evidence
        + f"""<h2>{tr("Sampled triangle pairs", "面片对示例")}</h2>
<p>{tr("Face and vertex IDs start at zero across the checked scene in instance traversal order. Coordinates are rounded here. See report.json for full precision.", "面和顶点按受检场景中实例的遍历顺序统一从 0 编号。坐标显示为近似值，完整精度见 report.json。")}</p>
<div class="faces"><table><thead><tr>
<th>{tr("Contact", "接触情况")}</th><th>{tr("Faces", "面编号")}</th>
<th>{tr("Vertex IDs", "顶点索引")}</th><th>{tr("World points · X, Y, Z", "世界坐标 · X, Y, Z")}</th>
</tr></thead><tbody>{"".join(rows)}</tbody></table></div>"""
    )


def _geometry_section(pair, tr):
    if not pair:
        return ""
    parts = [
        "<h2>" + tr("Geometry copy", "几何副本") + " · " + escape(pair["status"]) + "</h2>",
        "<p>" + tr(
            "This verdict applies to geometry.glb only. Review appearance, design and printability separately.",
            "该结论仅适用于 geometry.glb。外观、设计和可打印性需另行检查。",
        ) + "</p>",
    ]
    seams = pair["seams"]
    if seams["coverage"] == "complete":
        parts.append("<p>" + tr(
            f'Checked all {seams["checked_pairs"]:,} boundary pairs. UV splits {seams["uv_split"]:,}, normal splits {seams["normal_split"]:,}, unexplained {seams["unclassified"]:,}.',
            f'已检查全部 {seams["checked_pairs"]:,} 对边界。UV 差异 {seams["uv_split"]:,} 对，法线差异 {seams["normal_split"]:,} 对，未解释 {seams["unclassified"]:,} 对。',
        ) + "</p>")
    repair = pair.get("untangle", {})
    adjusted = repair.get("status") in ("repaired", "needs_review")
    if repair:
        parts.append("<h3>" + tr("Local crossing repair", "局部自交修复") +
                     " · " + escape(repair["status"]) + "</h3>")
    if adjusted:
        metrics = repair["metrics"]
        count = metrics["over_limit_faces"]
        examples = ", ".join(map(str, metrics["over_limit_examples"]))
        parts.append("<p>" + tr(
            f'Intersecting pairs {repair["before_pairs"]} → 0. Moved {metrics["changed_positions"]} positions across {metrics["changed_triangles"]} triangles.',
            f'自交由 {repair["before_pairs"]} 对降至 0 对。移动 {metrics["changed_positions"]} 个空间位置，涉及 {metrics["changed_triangles"]} 个面。',
        ) + "</p><p>" + tr(
            f'Maximum displacement {metrics["max_displacement_relative"]:.6%} of the original diagonal (limit 0.1%). Largest face normal change {metrics["max_normal_angle"]:.3f}° (limit 30°). Principal stretches {metrics["stretch_min"]:.6f} – {metrics["stretch_max"]:.6f} (limits 0.80 – 1.25).',
            f'最大位移占原包围盒对角线的 {metrics["max_displacement_relative"]:.6%}（上限 0.1%）。最大面法线转角为 {metrics["max_normal_angle"]:.3f}°（上限 30°）。主伸缩为 {metrics["stretch_min"]:.6f} 至 {metrics["stretch_max"]:.6f}（允许 0.80 至 1.25）。',
        ) + "</p>")
        if count:
            parts.append("<p><strong>" + tr(
                f'Review only. {count} faces exceeded the limits. Zero-based examples include {examples}.',
                f'仅供复核。共有 {count} 个面超出保真限制。示例面编号（从零起算）为 {examples}。',
            ) + "</strong></p>")
    if pair["blockers"]:
        parts.append("<p>" + tr("Geometry approval withheld", "几何副本未获通过") + " · " +
                     escape(", ".join(pair["blockers"])) + "</p>")
    for key in ("geometry", "render", "review_geometry", "review_render"):
        if pair.get(key + "_path"):
            name = key.replace("_", "-") + ".glb"
            parts.append(f'<p><a href="{name}" download>{name}</a> · '
                         f'<small>SHA-256　{pair[key + "_sha256"]}</small></p>')
    if pair["render"]:
        count = pair["render"]["image_types_fixed"]
        if adjusted:
            text = tr(
                f'Render indices, non-position attributes, materials and texture bytes match the source. Corrected image declarations {count}.',
                f'渲染索引、除坐标外的顶点属性、材质和纹理字节均与原件一致。修正图像格式声明 {count} 处。',
            )
        else:
            text = tr(
                f'Render indices, attributes, materials and texture bytes match the input. Corrected image declarations {count}.',
                f'渲染索引、顶点属性、材质及纹理字节均与输入一致。修正图像格式声明 {count} 处。',
            )
        parts.append("<p>" + text + "</p>")
    if pair["readback"]:
        n = pair["readback"]["indexed"]["faces"]
        if adjusted:
            text = tr(
                f'All {n:,} triangles retained in order. Render and geometry copies have identical oriented corners.',
                f'按原顺序保留全部 {n:,} 个三角面。修复后的渲染副本与几何副本的角点位置及顺序一致。',
            )
        else:
            text = tr(
                f'All {n:,} triangles retained in order. Maximum corner displacement 0.',
                f'按原顺序保留全部 {n:,} 个三角面，最大角点位移为零。',
            )
        parts.append("<p>" + text + "</p>")
    if pair["verification"]:
        checks = pair["verification"]["self_intersections"]
        parts.append("<p>" + tr("Self-intersections", "自交检查") + " · " +
                     checks["status"] + " · " + checks["coverage"] + "</p>")
        parts.append(_intersection_evidence(checks, tr))
    return "".join(parts)


def render(report, preview, lang):
    def tr(en, zh):
        return zh if lang == "zh" else en

    title = tr("Static GLB inspection", "静态 GLB 检查")
    status = report.get("glb_status", report["status"])
    auto = ""
    if "glb_status" in report:
        message = glb_advice(report, lang == "zh")
        auto = f'<aside><strong>Auto · {report["status"]}</strong> · {message}</aside>'
    attrs = report["attributes"]
    seams = report["seams"]
    rows = []
    review = report.get("review", False)
    copy = report["candidate"] if review else None

    def count(value):
        return tr("Incomplete", "未完成") if value is None else f"{value:,}"

    comparison = []
    for key, en, zh in (
        ("vertices", "Vertices", "顶点"),
        ("faces", "Triangles", "三角面"),
        ("boundary", "Boundary edges", "边界边"),
        ("nonmanifold", "Edges with >2 faces", "超过两面共用的边"),
        ("nonmanifold_vertices", "Non-manifold vertices", "非流形顶点"),
        ("duplicates", "Duplicate triangles", "重复三角面"),
        ("degenerate", "Zero-area triangles", "零面积三角面"),
        ("winding", "Winding conflicts", "绕序冲突"),
    ):
        a, b = report["indexed"][key], report["positions"][key]
        rows.append(f"<tr><td>{tr(en, zh)}</td><td>{count(a)}</td><td>{count(b)}</td></tr>")
        if copy:
            after = copy["readback"]["indexed"][key]
            comparison.append(
                f"<tr><td>{tr(en, zh)}</td><td>{count(a)}</td><td>{count(after)}</td></tr>"
            )
    edits = (report["candidate"] or {}).get("face_changes")
    removed_ids = [r["source_face_id"] for r in edits["rows"]] if edits else []
    verification = report["verification"]
    witnesses = []
    evidence = ""
    if verification:
        checks = verification["self_intersections"]
        witnesses = [
            (pair["faces"], np.asarray(pair["intersection_points"]))
            for pair in checks["pairs"][:8]
            if pair["violation"] and pair["intersection_points"]
        ]
        evidence = _intersection_evidence(checks, tr)
    views = "".join(
        f"<div>{_projection(preview, axes, removed_ids, witnesses)}{name}</div>"
        for name, axes in [("XY", [0, 1]), ("XZ", [0, 2]), ("YZ", [1, 2])]
    )
    reason = report["withheld_reason"]
    pair = report.get("geometry_copy")
    if pair:
        action = tr("The original file was kept.", "已保留原文件。")
    elif report["candidate"]:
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
    introduced = report["introduced_nonmanifold_vertices"]
    if introduced is None:
        action += " " + tr(
            "Vertex checks are incomplete. See the coverage reason in report.json.",
            "顶点检查未完成，具体原因见 report.json。",
        )
    elif introduced:
        isolated = report["introduced_without_overfull_edge"]
        action += " " + tr(
            f"New non-manifold locations after grouping: {introduced:,}. "
            f"Of these, {isolated:,} have disconnected fans without any incident edge shared by more than two faces. Inspect before welding.",
            f"坐标分组后新增 {introduced:,} 处非流形顶点。其中 {isolated:,} 处的面扇互不连通，且相邻边均未超过两面共用。焊接前请检查这些接触点。",
        )
    if attrs["image_mime_mismatches"]:
        examples = attrs.get("image_mime_examples", [])[:8]
        has_sig_mismatch = (not examples) or any(
            ex.get("declared") != ex.get("signature") for ex in examples
        )
        mime_conflicts = [ex for ex in examples if "mime_type" in ex]
        if has_sig_mismatch:
            action += " " + tr(
                "Image type and file signature disagree. Check the original texture metadata.",
                "图像类型与文件签名不符，请检查原始纹理元数据。",
            )
        if mime_conflicts:
            en_parts = []
            zh_parts = []
            for ex in mime_conflicts:
                idx = ex["image"]
                declared = str(ex.get("declared", ""))[:64]
                sig = str(ex.get("signature", ""))[:64]
                mime = str(ex.get("mime_type", ""))[:64]
                if declared == sig:
                    en_parts.append(
                        f"image {idx}: mimeType {mime} conflicts with data URI and bytes ({sig})"
                    )
                    zh_parts.append(
                        f"图像 {idx}：mimeType {mime} 与数据 URI 及文件签名（{sig}）冲突"
                    )
                else:
                    en_parts.append(
                        f"image {idx}: data URI {declared}, mimeType {mime}, signature {sig}"
                    )
                    zh_parts.append(
                        f"图像 {idx}：数据 URI {declared}、mimeType {mime}、文件签名 {sig}"
                    )
            action += " " + tr(
                f"Conflicting image mimeType field ({'; '.join(en_parts)}). Check the original texture metadata.",
                f"图像 mimeType 字段冲突（{'；'.join(zh_parts)}），请检查原始纹理元数据。",
            )
    if verification:
        target = tr("Source", "源文件")
        if verification["target"] == "candidate":
            if report["candidate"]:
                target = tr("Reopened copy", "回读副本")
            else:
                target = tr("Withheld copy", "未发布的副本")
                evidence += (
                    f"<small>{target} · SHA-256　{verification['sha256']}</small>"
                )
        links = verification["vertex_links"]
        detail = (
            f"{target} · {tr('Non-manifold vertices', '非流形顶点')} "
            f"{links['non_manifold_vertices']:,} · "
            f"{tr('Self-intersections', '自交检查')} {checks['status']} "
            f"({checks['coverage']}) · "
            f"{tr('Confirmed pairs', '已确认相交面片对')} ≥ "
            f"{checks['violation_count_at_least']:,}"
        )
    elif report["strict"]:
        detail = tr(
            "Initial checks blocked strict verification. The closed-ring and intersection checks did not run.",
            "未通过前置检查，未执行严格闭环复核和自交检查。",
        )
    else:
        detail = tr(
            "Use --strict to verify closed rings and check self-intersections.",
            "请使用 --strict 复核顶点闭环并检查自交。",
        )
    gate = tr("Closed geometry", "闭合几何验收")
    if pair:
        gate = tr("Source · indexed geometry", "原件 · 原始索引几何")
        detail = tr(
            "Source inspection and the separate geometry copy have independent verdicts.",
            "原始索引检查与几何副本的验收结论分别列出。",
        )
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
        changes = f"""<h2>{tr("Reopened copy", "回读副本")}</h2>
<p>{tr("Zero-area faces removed", "已移除零面积面")} <b>{zero:,}</b> ·
{tr("Repeated oriented faces removed", "已移除同向重复面")} <b>{repeated:,}</b></p>
<table><thead><tr><th>{tr("By index", "按索引统计")}</th><th>{tr("Source", "源文件")}</th>
<th>{tr("Copy", "副本")}</th></tr></thead><tbody>{"".join(comparison)}</tbody></table>
<p><strong>{tr("Remaining flags", "残留风险")}</strong> · <code>{escape(flags)}</code></p>
<small>candidate.glb · SHA-256　{copy["sha256"]}</small>"""
    delta = report["vertex_changes"]
    comparisons = [(tr("Grouping · XYZ", "坐标分组 · XYZ"), delta["grouping"])]
    if delta["copy"]:
        label = tr("Copy", "副本") if report["candidate"] else tr("Withheld copy", "未输出的副本")
        comparisons.extend([
            (label + tr(" · ID", " · 索引"), delta["copy"]["indexed"]),
            (label + " · XYZ", delta["copy"]["positions"]),
        ])
    delta_rows = []
    for name, change in comparisons:
        values = "".join(
            f"<td>{count(change[field])}</td>"
            for field in ("resolved_defects", "persistent_defects", "introduced_defects")
        )
        delta_rows.append(f"<tr><td>{name}</td>{values}</tr>")
    if "introduced" in preview:
        legend = (
            '<span style="color:#137553"> · ' + tr("Indexed only", "仅原索引异常")
            + '</span><span style="color:#865000"> · ' + tr("Both views", "两视图均异常")
            + '</span><span style="color:#bd1733"> · ' + tr("Grouped only", "仅分组后异常")
            + "</span>"
        )
    else:
        legend = (
            '<span style="color:#5424ad"> · ' + tr("Indexed vertices", "原始索引顶点")
            + '</span><span style="color:#a62c00"> · ' + tr("Grouped vertices", "分组顶点")
            + "</span>"
        )
    if edits:
        changes += _face_table(edits, tr)
        if not review:
            changes += f"<p><small>candidate.glb · SHA-256　{edits['candidate_sha256']}</small></p>"
        legend += (
            '<span style="color:#1749a2"> · '
            + tr("Removed faces shown in the table", "表中所列移除面")
            + "</span>"
        )
    if witnesses:
        legend += (
            '<span style="color:#bf123e"> · '
            + tr(
                "Confirmed intersections on the checked geometry",
                "受检几何中已确认的自交",
            )
            + "</span>"
        )
    style = """body{background:#f7f8f4;color:#17343d;font:16px/1.55 system-ui,sans-serif;margin:0}
main{max-width:950px;margin:3em auto;padding:0 4vw}h1{font-size:clamp(24px,4vw,36px);overflow-wrap:anywhere;margin:5px 0}
h2{font-size:21px;margin:1.6em 0 .5em}header{border-top:4px solid #007378;padding-top:1em}
small,code{overflow-wrap:anywhere;color:#415c64}strong{color:#075d62}aside{padding:16px;background:#e1eeeb;margin:16px 0}
.feedback{margin:1.5em 0;font-size:14px}.feedback nav{display:flex;flex-wrap:wrap;gap:6px 18px}
.feedback summary{cursor:pointer;color:#075d62;font-weight:600;margin-bottom:10px}
@media print{.feedback{display:none}}
a{color:#075d62}.faces{overflow:auto}.faces table{white-space:nowrap}
table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}td,th{text-align:right;padding:7px;border-bottom:1px solid #c5d3d6}th{color:white;background:#203e48}
td:first-child,th:first-child{text-align:left}section{display:flex;text-align:center;background:white}section div{width:33.33%}
svg{width:100%;display:block}span{font-weight:600}footer{margin-top:2em;border-top:1px solid #c5d3d6}
@media(max-width:600px){section{display:block}section div{width:100%}td,th{padding:5px;font-size:14px}}"""
    return f"""<!doctype html><html lang="{lang}"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="referrer" content="no-referrer">
<meta http-equiv="x-dns-prefetch-control" content="off">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{
        title
    }</title><style>{style}</style></head>
<body><main><header>{title} · {tr("Index checks", "索引检查")} <strong>{
        status
    }</strong><h1>{escape(report["source_name"])}</h1>
<small>SHA-256　{report["source_sha256"]}</small></header>
{auto}
{_geometry_section(pair, tr)}
<h2>{gate} · {report["delivery_status"]}</h2>
<p>{escape(detail)}</p>
{evidence}
<aside>{escape(action)}</aside>
{changes}
<h2>{tr("One source, two views", "同一输入的两种视图")}</h2>
<table><thead><tr><th>{tr("Source", "源文件")}</th><th>{
        tr("Indexed", "原始索引")
    }</th><th>{tr("Exact positions", "精确坐标分组")}</th></tr></thead>
<tbody>{"".join(rows)}</tbody></table>
<p>{
        tr(
            "This table simulates grouping without editing the source. Boundary loss alone cannot distinguish UV seams, hard edges and coincident parts.",
            "此表模拟坐标分组，原件保持不变。仅凭边界消失无法区分 UV 接缝、硬边与重合部件。",
        )
    }</p>
<h2>{tr("Non-manifold vertex changes", "非流形顶点变化")}</h2>
<div class="faces"><table><thead><tr><th>{tr("Comparison", "比较范围")}</th>
<th>{tr("Before only", "仅之前异常")}</th><th>{tr("Both", "持续异常")}</th>
<th>{tr("New", "新增异常")}</th></tr></thead><tbody>{"".join(delta_rows)}</tbody></table></div>
<p>{tr("Grouping compares unique XYZ locations on the source. Copy rows compare each view against the reopened file. Rings below show the source simulation only.", "坐标分组按源文件中不同的 XYZ 位置统计。副本行在同一视图下比较原件与回读副本。下图圆圈仅标记源文件的模拟分组结果。")}</p>
<h2>{tr("Sampled edges and vertices in world space", "世界坐标中的抽样边与顶点")}</h2>
<section>{views}</section>
<p><span style="color:#007378">{tr("Original boundary", "原始边界")}</span> ·
<span style="color:#a13b95">{tr("Original >2 faces", "原始超过两面共边")}</span> ·
<span style="color:#bd380c">{tr("Grouped >2 faces", "分组后超过两面共边")}</span>{
        legend
    }</p>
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
    }</p></footer>{feedback(report, tr)}</main></body></html>"""
