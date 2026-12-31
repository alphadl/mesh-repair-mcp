"""Self-contained, script-free mesh reports for a browser or a printed record."""

from html import escape

from ._report_views import projections


_STYLE = """
*{box-sizing:border-box}
body{margin:0;background:#edf2f5;color:#17344a;font:16px/1.55 system-ui,sans-serif;
font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
main{margin:auto;max-width:1070px;padding:25px}
header,footer,.line,.pair{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}
header{margin-bottom:16px}header b{font-size:15px;letter-spacing:.12em}
header b:before{content:"◩";color:#087c70;margin-right:9px}
section{background:white;margin-bottom:16px;border:1px solid #d7e3e8;border-radius:16px;padding:24px}
h1,h2,h3,p,figure{margin:0}h1{font-size:clamp(24px,4vw,34px);line-height:1.2;letter-spacing:-.03em}
h2{font-size:20px;letter-spacing:-.02em}h3{font-size:15px}
p,small,.muted,footer{font-size:14px;color:#496274}p{margin-top:9px}
.hero{border-top:5px solid var(--ink)}.hero h1,strong{color:var(--ink)}
.pass{--ink:#05675e;--wash:#e3f5f0}.fail{--ink:#aa3916;--wash:#fff0e8}
.unknown{--ink:#805300;--wash:#fff4d7}
.tag{color:var(--ink);background:var(--wash);font-size:13px;font-weight:700;display:inline-block;
padding:3px 10px;border-radius:8px}
.call{background:var(--wash);padding:13px 16px;border-radius:10px;margin-top:15px}
.call b{color:var(--ink);margin-right:7px}
.metrics{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:12px;margin-top:18px}
.stat{border-left:2px solid #ccdce3;padding-left:13px}
.stat b,.stat strong{display:block;font-size:22px}
.pair{align-items:stretch;flex-wrap:nowrap;margin-top:14px}
figure{flex:1;background:#f3f7f8;border-radius:12px;min-width:0}
figcaption{padding:14px 18px 0}img{width:100%;display:block;border-radius:12px}
input{position:absolute;opacity:0}
label{display:inline-block;padding:6px 12px;border-radius:8px;font-size:14px;cursor:pointer;color:#496274}
#angle:checked~.line [for=angle],#top:checked~.line [for=top]{background:#193e54;color:white}
#angle:focus-visible~.line [for=angle],#top:focus-visible~.line [for=top]{outline:3px solid #f79937}
#angle:checked~.pair .top,#top:checked~.pair .angle{display:none}
.key{color:#ae4013}table{width:100%;border-collapse:collapse;font-size:14px;margin-top:12px}
th,td{text-align:left;border-bottom:1px solid #e2eaee;padding:10px 9px}
thead th{background:#f3f7f8;font-size:13px}tbody th{font-weight:550}
td:last-child{text-align:right}th:last-child{text-align:right}tr{break-inside:avoid}
code{font-size:13px}footer{padding:0 2px}
.feedback{margin-top:16px;border-top:1px solid #cbd8df;padding-top:12px;font-size:14px}
.feedback nav{display:flex;flex-wrap:wrap;gap:6px 18px}
.feedback a{color:#05675e;text-underline-offset:3px}
.feedback small{display:block;margin-top:6px}
@media(max-width:650px){
main{padding:12px}section{padding:15px}header{gap:3px}.pair{display:block}
figure+figure{margin-top:12px}.metrics{grid-template-columns:1fr 1fr}
th,td,thead th,.tag{padding:7px 4px;font-size:12px}.stat b,.stat strong{font-size:18px}
}
@media print{
@page{margin:10mm}body,main{background:white;padding:0}body{font-size:12px}
section{padding:12px;margin-bottom:8px;break-inside:avoid}
header,p,small,th,td,.tag,footer{font-size:11px}th,td{padding:4px 6px}
label,input,.feedback{display:none}.pair{display:flex}figure+figure{margin:0}
img{max-height:55mm;object-fit:contain}.metrics{grid-template-columns:repeat(4,1fr)}
.stat b,.stat strong{font-size:16px}
}
"""

_NAMES = {
    "topology": ("Mesh topology", "网格拓扑"),
    "self_intersections": ("Self-intersections", "网格自相交"),
    "closed": ("Closed surface", "表面封闭"),
    "components": ("Connected components", "连通分量数"),
    "genus": ("Genus", "亏格"),
    "euler_characteristic": ("Euler characteristic", "欧拉示性数"),
    "dimensions": ("Dimensions X × Y × Z", "外形尺寸 X × Y × Z"),
    "holes": ("Hole pattern", "通孔综合检查"),
    "bounds": ("Coordinate limits", "坐标范围"),
    "surface_distance": ("Surface distance", "表面距离"),
    "normal_deviation": ("Normal angle (°)", "法线夹角 (°)"),
    "minimum_thickness": ("Sampled thickness", "采样厚度"),
    "reference_constraints": ("Reference mesh required", "缺少参考网格"),
    "num_faces": ("Triangles", "三角面数"),
    "num_vertices": ("Vertices", "顶点数"),
    "num_components": ("Connected components", "连通分量数"),
    "boundary_edges": ("Boundary edges", "边界边数"),
    "non_manifold_edges": ("Non-manifold edges", "非流形边数"),
    "non_manifold_vertices": ("Non-manifold vertices", "非流形顶点数"),
    "inward_components": ("Inward shells", "朝内的壳体数"),
    "degenerate_faces": ("Degenerate faces", "退化面数"),
    "duplicate_faces": ("Duplicate faces", "重复面数"),
    "duplicate_vertices": ("Duplicate vertices", "重复顶点数"),
    "unused_vertices": ("Unused vertices", "未使用顶点数"),
    "winding_consistent": ("Consistent winding", "面绕序一致"),
    "is_closed": ("Closed surface", "表面封闭"),
}


def _text(value):
    return escape(str(value)[:1000])


def _file(path):
    return _text(str(path).replace("\\", "/").split("/")[-1])


def _number(value):
    if isinstance(value, (list, tuple)):
        return " × ".join(_number(item) for item in value)
    if isinstance(value, float):
        return f"{value:.7g}"
    return "—" if value is None else _text(value)


def _table(headings, rows):
    head = "".join(f"<th scope=col>{item}</th>" for item in headings)
    body = "".join(
        f"<tr><th scope=row>{label}</th>"
        + "".join(f"<td>{cell}</td>" for cell in cells)
        + "</tr>"
        for label, *cells in rows
    )
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def _tag(t, verdict):
    names = {
        "pass": ("Pass", "通过"),
        "fail": ("Fail", "未通过"),
        "unknown": ("Review", "待复核"),
    }
    key = verdict if verdict in names else "unknown"
    return f'<span class="tag {key}">{t(*names[key])}</span>'


def _stat(label, value, highlight=False):
    element = "strong" if highlight else "b"
    return f"<div class=stat><small>{label}</small><{element}>{value}</{element}></div>"


def _spacing(t, holes, contract):
    request = contract.get("expected_hole_spacing")
    actual = holes.get("measured_spacing")
    if actual is None:
        return ""
    if not request:
        return f"<p>{t('Measured center spacing', '实测孔中心距')} <b>{_number(actual)}</b></p>"
    target = request["distance"]
    tol = holes["spacing_tolerance"]
    error = actual - target
    excess = max(0, holes["spacing_error"] - tol)
    css = {"pass": "pass", "fail": "fail"}.get(holes["spacing_status"], "unknown")
    cells = [
        _stat(
            t("Drawing spacing", "图纸孔中心距"), f"{_number(target)} ± {_number(tol)}"
        ),
        _stat(t("Measured spacing", "实测孔中心距"), _number(actual)),
        _stat(t("Measured − target", "实测 − 目标"), f"{error:+.6g}", True),
        _stat(t("Excess over limit", "超出公差"), f"{excess:.6g}", True),
    ]
    return f'<div class="metrics {css}">{"".join(cells)}</div>'


def _measurement(value, tolerance):
    """Keep numerical noise legible without losing very small tolerances."""
    if isinstance(value, (list, tuple)):
        return "(" + ", ".join(_measurement(v, tolerance) for v in value) + ")"
    if 0 < abs(value) < tolerance * 1e-4:
        return "≈ 0"
    return _number(value)


def _bores(t, holes, contract):
    if not holes:
        return ""
    expected = contract.get("expected_holes", [])
    count = holes.get("actual_count")
    count_status = "unknown"
    if count is not None:
        count_status = "pass" if count == holes["expected_count"] else "fail"
    rows = [
        (
            t("Hole count", "通孔数量"),
            _number(holes["expected_count"]),
            _number(count),
            "—",
            _tag(t, count_status),
        )
    ]
    if "spacing_status" in holes:
        tol = holes["spacing_tolerance"]
        rows.append(
            (
                t("Hole spacing", "孔中心距"),
                _number(contract["expected_hole_spacing"]["distance"]),
                _number(holes["measured_spacing"]),
                f"{_measurement(holes['spacing_error'], tol)} / {_number(tol)}",
                _tag(t, holes["spacing_status"]),
            )
        )
    for item in sorted(
        holes.get("measurements", []), key=lambda v: v["expected_index"]
    ):
        i = item["expected_index"]
        target = expected[i]
        tol = item["tolerance"]
        label = t("Hole ", "孔 ") + str(i + 1)
        for key, name, error in [
            ("center", t("XY center", "XY 中心"), "center_error"),
            ("diameter", t("Diameter", "直径"), "diameter_error"),
        ]:
            # Tolerances on XY apply to Euclidean distance, not to each axis.
            passed = item[error] <= tol
            rows.append(
                (
                    label + " · " + name,
                    _measurement(target[key], tol),
                    _measurement(item[key], tol),
                    f"{_measurement(item[error], tol)} / {_number(tol)}",
                    _tag(t, "pass" if passed else "fail"),
                )
            )
        if "pin_diameter" in target:
            gap = (
                _number(item["radial_clearance"])
                if item["pin_center_inside"]
                else t("Axis outside", "轴心在孔外")
            )
            rows.append(
                (
                    label
                    + " · "
                    + t("Pin clearance", "销径向间隙")
                    + " Ø"
                    + _number(target["pin_diameter"]),
                    "≥ " + _number(target["min_radial_clearance"]),
                    gap,
                    "—",
                    _tag(t, item["clearance_status"]),
                )
            )
    title = t("Through-hole measurements", "通孔实测")
    note = t(
        "XY error is center distance. Diameters are fitted to rim vertices. Pin clearance, if requested, covers straight axial insertion only.",
        "中心偏差按 XY 平面距离计算。直径由孔口顶点拟合。若指定了销径，间隙仅针对沿轴线直插。",
    )
    if not holes.get("measurements"):
        note = t(
            "Center and diameter comparison unavailable. Check the hole count and confirm this is a flat plate with straight round holes through Z.",
            "未能比较孔位与直径。请检查孔数，并确认模型是沿 Z 轴开圆形直通孔的平板。",
        )
        note += " " + _text(holes.get("details", ""))
    table = _table(
        (
            t("Feature", "特征"),
            t("Target", "目标"),
            t("Measured", "实测"),
            t("Error / limit", "偏差 / 上限"),
            t("Result", "结果"),
        ),
        rows,
    )
    return f"<section><div class=line><h2>{title}</h2>{_tag(t, holes['status'])}</div>{table}<p>{note}</p></section>"


def _check_values(t, key, check):
    if key == "holes":
        target = t("All requested features", "所有指定特征")
        if check["status"] == "unknown":
            return target, t("Incomplete", "检查不完整")
        if check["status"] == "pass":
            return target, t("Within limits", "符合要求")
        if check.get("actual_count") != check["expected_count"]:
            return target, t("Wrong hole count", "通孔数量不符")
        failures = []
        if check.get("spacing_status") == "fail":
            failures.append(t("Spacing", "孔距"))
        for item in check.get("measurements", []):
            if item["status"] == "fail":
                failures.append(t("Hole ", "孔 ") + str(item["expected_index"] + 1))
        return target, " · ".join(failures) or t("See measurements", "参见通孔实测")
    if key == "bounds":
        target = check["requested"]
        return (
            _number(target["min"]) + " … " + _number(target["max"]),
            _number(check["actual_min"]) + " … " + _number(check["actual_max"]),
        )
    if key == "closed":
        return t("Yes", "是"), t("Yes", "是") if check["status"] == "pass" else t(
            "No", "否"
        )
    if key == "topology":
        return t("No defects", "无缺陷"), {
            "pass": t("Clear", "未发现异常"),
            "fail": t("Defects found", "存在缺陷"),
        }.get(check["status"], "—")
    if key == "self_intersections":
        if check["status"] == "fail":
            return t("None", "无"), t("Detected", "存在相交")
        complete = check.get("coverage") == "complete_float"
        return t("None", "无"), t(
            "None in float search", "浮点全检未发现"
        ) if complete else t("Limited search", "部分检查")
    if "threshold" in check:
        field = {
            "minimum_thickness": "minimum_normal_ray_candidate",
            "surface_distance": "sampled_max",
            "normal_deviation": "sampled_max_degrees",
        }[key]
        return ("≥ " if key == "minimum_thickness" else "≤ ") + _number(
            check["threshold"]
        ), _number(check.get(field))
    target = _number(check.get("expected"))
    if "absolute_tolerance" in check:
        target += " ± " + _number(check["absolute_tolerance"])
    return target, _number(check.get("actual"))


def _checks(t, original, current, compare):
    rows = []
    for key, check in current["checks"].items():
        label = t(*_NAMES[key]) if key in _NAMES else _text(key)
        target, value = _check_values(t, key, check)
        cells = [label, target]
        if compare:
            prior = original["checks"].get(key, {})
            cells.append(_check_values(t, key, prior)[1] if prior else "—")
        rows.append((*cells, value, _tag(t, check["status"])))
    headings = [t("Check", "检查项"), t("Target", "要求")]
    if compare:
        headings.append(t("Before", "原始"))
    headings += [
        t("After", "处理后") if compare else t("Measured", "实测"),
        t("Result", "结果"),
    ]
    table = _table(headings, rows)
    note = t(
        "Results apply to the last model shown. Sampling can reveal a violation but cannot verify every point. A dash means no value was reported.",
        "结论针对最后展示的模型。采样能发现违规点，无法证明所有点都合格。横线表示没有该数值。",
    )
    return f"<section><h2>{t('Verification', '逐项检查')}</h2>{table}<p>{note}</p></section>"


def _geometry(t, original, current, compare, labels):
    rows, featured = [], []
    for key, names in _NAMES.items():
        if key not in current:
            continue
        old, new = original.get(key), current[key]
        name = t(*names)

        def value(v):
            if isinstance(v, bool):
                return t("Yes", "是") if v else t("No", "否")
            return _number(v)

        delta = "—"
        if key not in (
            "num_faces",
            "num_vertices",
            "num_components",
            "euler_characteristic",
            "genus",
            "is_closed",
        ):
            if (
                old != new
                or (key == "winding_consistent" and new is False)
                or (key != "winding_consistent" and new)
            ):
                shown = value(old) + " → " + value(new) if old != new else value(new)
                featured.append(_stat(name, shown))
        if type(old) is int and type(new) is int and new != old:
            delta = f"{new - old:+d}"
        rows.append(
            (name, value(old), value(new), delta) if compare else (name, value(old))
        )
    headings = [t("Metric", "指标"), *labels]
    if compare:
        headings.append(t("Change", "变化量"))
    return _table(headings, rows), "".join(featured[:4])


def _views(t, before, after, labels):
    angled, top = projections(before, after)
    figures = []
    for mesh, label, image, plan in zip((before, after), labels, angled, top):
        note = f"{len(mesh.vertices):,} {t('vertices', '个顶点')} · {len(mesh.faces):,} {t('triangles', '个三角面')}"
        if image[1] or plan[1]:
            note += " · " + t("Sampled point preview", "采样点预览")
            if image[1] != plan[1]:
                note += " · " + (t("Top", "俯视") if plan[1] else t("Angled", "斜视"))
        figures.append(f"""<figure><figcaption class=line><h3>{label}</h3><small>{note}</small></figcaption>
        <img class=angle alt="{label} · {t("Angled", "斜视")}" src="{image[0]}">
        <img class=top alt="{label} · {t("Top", "俯视")}" src="{plan[0]}"></figure>""")
    title = (
        t("Same scale comparison", "同尺度对比")
        if after is not None
        else t("Input geometry", "原始模型")
    )
    legend = t(
        "Orange marks visible boundary, non-manifold or winding-conflict edges, duplicate faces and back faces. Open edges can be intentional. Point previews omit highlighting.",
        "橙色标示可见的边界边、非流形边、绕序冲突边、重复面及背面。开放边界可能符合设计。采样点预览不做标色。",
    )
    return f"""<section>
    <input id=angle type=radio name=view checked><input id=top type=radio name=view>
    <div class=line><h2>{title}</h2>
    <div><label for=angle>{t("Angled", "斜视")}</label><label for=top>{t("Top", "俯视")}</label></div></div>
    <div class=pair>{"".join(figures)}</div><p><b class=key>●</b> {legend}</p></section>"""


def _advice(t, data, current):
    reason = data["reason"]
    if reason == "export_failed":
        return t(
            "Check the destination and export diagnostics. Retry in a fresh directory.",
            "请检查导出目录与失败详情，再用新目录重试。",
        )
    if reason == "export_mismatch":
        return t(
            "Reopened geometry failed verification. Review precision and format before retrying.",
            "重新读取后未通过复验。请检查文件精度与格式。",
        )
    if reason == "repair_blocked" and data.get("restore_missing"):
        return t(
            "Check the approved solid, triangle correspondence and remaining requirements. No faces can be inferred from the boundary alone.",
            "核对参考实体、原有三角面的对应关系和未通过的要求。不能只凭开口判断应补哪些面。",
        )
    if reason == "repair_blocked":
        return t(
            "The repair guard stopped delivery. Review the original seams and small features before editing.",
            "修复保护机制拦截了交付。请先检查原始接缝与微小特征。",
        )
    if data["status"] == "ready":
        return t(
            "Confirm units, fit and any untested drawing requirements before use.",
            "使用前请核对单位、装配配合以及未检查的图纸要求。",
        )
    failed = current["failed_checks"]
    if "holes" in failed:
        return t(
            "Correct the hole pattern in the source CAD model and export again. Cleanup cannot restore design intent.",
            "请在 CAD 源模型中修正未通过的通孔特征并重新导出。网格清理无法推断设计意图。",
        )
    if set(failed) & {
        "dimensions",
        "bounds",
        "components",
        "genus",
        "euler_characteristic",
    }:
        return t(
            "Check units and design features in the CAD source, then re-export.",
            "请在 CAD 源模型中核对单位和设计特征后重新导出。",
        )
    if "closed" in failed:
        return t(
            "Inspect the open edges. Confirm intended openings before closing any gap.",
            "请查看开放边界，确认哪些开口属于设计，再决定是否补面。",
        )
    if "reference_constraints" in current["unknown_checks"]:
        return t(
            "Supply an independent approved mesh with --reference to check deviation. Never use this input as its own reference.",
            "请用 --reference 指定独立的核准模型以验证偏差，不能用待修文件自身作为参考。",
        )
    if current["topology"].get("inward_components"):
        return t(
            "Inspect shell orientation and check whether inward shells represent cavities.",
            "请检查壳体朝向，并确认朝内的壳体是否表示空腔。",
        )
    if "self_intersections" in failed:
        return t(
            "Resolve intersecting faces and check the mesh again.",
            "请修正自相交的三角面后重新检查。",
        )
    return t(
        "Review the unresolved checks and diagnostics before sharing this mesh.",
        "交付前请核对未通过、待复核的检查项和诊断详情。",
    )


def _edits(t, changes):
    if not changes:
        return ""
    reasons = {
        "duplicate": t("Duplicate removed", "删除重复面"),
        "degenerate": t("Degenerate removed", "删除退化面"),
        "winding_reversed": t("Winding reversed", "翻转绕序"),
        "added": t("Added", "新增面"),
        "removed": t("Removed", "删除面"),
        "moved": t("Moved", "移动"),
    }
    top = t("Face changes", "逐面变更")
    if changes.get("target") == "withheld_candidate":
        top += t(" · Withheld candidate", " · 未交付候选")
    count = changes["changed_faces"]
    note = t("Face IDs start at zero. Distances use model units.",
             "面编号从 0 开始，位移使用模型单位。")
    maximum = _number(changes["max_displacement"])
    label = t("Max vertex displacement", "最大顶点位移")
    rows = [[_number(r["source_face_id"]), _number(r["candidate_face_id"]),
             reasons[r["reason"]], _number(r["max_displacement"])] for r in changes["rows"]]
    body = _table([t("Input face", "原面"), t("Copy face", "副本面"),
                   t("Change", "变更"), t("Max displacement", "最大位移")], rows) if rows else ""
    if changes["csv_path"]:
        body += ('<p><a href="face_changes.csv" download>'
                 + t("All changed faces (CSV)", "全部变更面（CSV）") + '</a></p>')
    return (f"<section><h2>{top} · {count}</h2><p>{label} <b>{maximum}</b> · {note}</p>"
            f"{body}</section>")


def _contacts(t, original, current, compare):
    parts = []
    for label, check in [(t("Input", "原件"), original)] + (
        [(t("Candidate", "候选"), current)] if compare else []
    ):
        evidence = check.get("intersections")
        if not evidence or evidence["status"] == "pass":
            continue
        reasons = ", ".join(map(_text, evidence.get("coverage_reasons", [])))
        title = t("Triangle contacts", "三角面接触")
        note = t("Face IDs start at zero. Counts are lower bounds for incomplete searches.",
                 "面编号从 0 开始。搜索不完整时，检出数仅为下限。")
        count = evidence["violation_count_at_least"]
        total = t("Confirmed", "已确认相交")
        rows = [[_number(pair["faces"][0]), _number(pair["faces"][1]),
                 _text(pair["relation"]), t("Yes", "是") if pair["violation"] else t("Uncertain", "待定")]
                for pair in evidence["pairs"]]
        table = _table([t("Face A", "面 A"), t("Face B", "面 B"),
                        t("Relation", "关系"), total], rows) if rows else ""
        parts.append(f"<section><h2>{title} · {label}</h2><p>{total} {count} · {note}</p>"
                     f"{table}<p>{reasons}</p></section>")
    return "".join(parts)


def render_report(data, before, after=None) -> str:
    """Render an offline report using the verifier's decisions and measured geometry."""
    zh = data["language"] == "zh"

    def t(en, cn):
        return cn if zh else en

    status = data["status"]
    tone, verdict = {
        "ready": ("pass", t("Checks passed", "检查通过")),
        "failed": ("fail", t("Checks failed", "检查未通过")),
        "needs_review": ("unknown", t("Review needed", "需要复核")),
    }[status]
    if data["reason"] == "export_failed":
        verdict = t("Export failed", "导出失败")
    elif data["reason"] == "export_mismatch":
        verdict = t("Export failed verification", "导出复验未通过")
    elif data["reason"] == "repair_blocked":
        verdict = t("Repair blocked", "已拦截修复")
    published = data["output_path"] and data["export_verified"] and status == "ready"
    if published:
        delivery = (
            t("Export reopened and verified", "导出文件已重新读取并通过复验")
            + " · "
            + _file(data["output_path"])
        )
    elif data["mode"] == "inspect":
        delivery = t("Inspection only · No new mesh", "仅检查 · 未生成新网格")
    elif data["reason"] == "already_ready":
        delivery = t("Original passed · No copy needed", "原件通过 · 无需生成副本")
    else:
        delivery = t("Output withheld · No new mesh", "已阻止导出 · 未交付新网格")
    contract = data.get("acceptance") or {}
    scope = (
        t("Geometry and declared requirements", "网格几何与已声明的要求")
        if contract and data.get("scope") != "geometry_only"
        else t(
            "Geometry only · No drawing requirements supplied",
            "仅检查网格几何 · 未提供图纸要求",
        )
    )
    limits = t(
        "Distances use model units. These checks do not certify manufacturing readiness.",
        "长度以模型单位表示。检查结果不能代替可制造性评估。",
    )
    profile = t("Solid", "实体") if data["profile"] == "solid" else t("Surface", "曲面")
    file = _file(data["input_path"])
    labels = [t("Input", "原件")]
    if after is not None:
        labels.append(
            t("Verified output", "复验后的文件")
            if published
            else t("Candidate · withheld", "候选 · 未交付")
        )
    original = data["before"]
    current = data.get("after") or original
    geometry, changes = _geometry(
        t, original["topology"], current["topology"], after is not None, labels
    )
    holes = current["checks"].get("holes", {})
    spotlight = _spacing(t, holes, contract)
    if changes and not spotlight:
        spotlight = f"<div class=metrics>{changes}</div>"
    operations = " → ".join(_text(op) for op in data.get("operations", []))
    log = (
        f"<p>{t('Operations', '执行操作')} · <code>{operations}</code></p>"
        if operations
        else ""
    )
    notes = list(data.get("details", [])) + list(current.get("review_reasons", []))
    exact = (data.get("guard") or {}).get("exact_indexed_surface")
    if exact is not None:
        guard = (
            t(
                "Triangle surface preserved by cleanup",
                "清理前后三角面覆盖的几何表面一致",
            )
            if exact
            else t("Surface preservation unverified", "未通过表面一致性检查")
        )
        log += f"<p>{guard}</p>"
    precision = data.get("stl_readback")
    if precision:
        encoding = "ASCII STL" if precision["encoding"] == "ascii" else t("Binary STL", "二进制 STL")
        label = t("Maximum vertex displacement on readback", "回读后相对导出前的最大顶点位移")
        displacement = _number(precision["max_vertex_displacement"])
        log += f"<p>{encoding} · {label} {displacement}</p>"
    if data.get("reference"):
        name = _file(data["reference"]["path"])
        certified = current["coverage"]["surface_distance"] == "exact_oriented_triangles"
        method = (t("Exact oriented triangle match", "有向三角面完全匹配") if certified
                  else t("Exact match unproven", "未证实完全匹配"))
        log += f"<p>{t('Reference', '参考模型')} · {name} · {method}</p>"
        if data.get("restoration"):
            count = data["restoration"]["restored_faces"]
            log += f"<p>{t('Missing faces restored from reference', '按参考模型补回的缺面数')} · {count}</p>"
    if notes:
        log += (
            f"<h3>{t('Diagnostic details', '诊断原文')}</h3><ul>"
            + "".join(f"<li>{_text(note)}</li>" for note in notes)
            + "</ul>"
        )
    title = t("Mesh inspection report", "网格检查报告")
    return f"""<!doctype html>
<html lang="{"zh-CN" if zh else "en"}"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="referrer" content="no-referrer">
<meta http-equiv="x-dns-prefetch-control" content="off">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title} · {file}</title><style>{_STYLE}</style></head>
<body><main><header><b>MESH REPAIR MCP</b><small>{title} · {profile}</small></header>
<section class="hero {tone}"><div class=line><h1>{verdict}</h1><span class=tag>{delivery}</span></div>
<p><bdi>{file}</bdi> · <b>{scope}</b></p><p>{limits}</p>
{spotlight}
<div class=call><b>{t("Next step", "建议下一步")}</b>{_advice(t, data, current)}</div></section>
{_views(t, before, after, labels)}
{_edits(t, data.get("face_changes"))}
{_contacts(t, original, current, after is not None)}
{_bores(t, holes, contract)}
{_checks(t, original, current, after is not None)}
<section><h2>{t("Geometry details", "网格详情")}</h2>{log}{geometry}</section>
<footer><span>{t("Offline report · Rounded display values", "离线报告 · 显示值经过舍入")}</span>
<span>{t("Full precision and diagnostics", "完整精度与诊断数据")} · report.json</span></footer>
<div class=feedback>
<nav><b>{t("Feedback on GitHub", "在 GitHub 反馈")}</b>
<a href="https://github.com/alphadl/mesh-repair-mcp/issues/new?template=cad-regression.yml" rel="noreferrer noopener">{t("Report a mesh issue", "反馈网格问题")}</a>
<a href="https://github.com/alphadl/mesh-repair-mcp/issues/new?template=integration.yml" rel="noreferrer noopener">{t("Share an integration", "分享接入案例")}</a>
<a href="https://github.com/alphadl/mesh-repair-mcp/issues/new?template=missing-tool.yml" rel="noreferrer noopener">{t("Request a tool", "建议新增工具")}</a></nav>
<small>{t("Issues are public. These links send no report data. Share a synthetic example only.", "反馈内容将公开展示。链接不会发送报告数据，请只分享合成示例。")}</small>
</div>
</main></body></html>"""
