"""Offline, opt-in diagnostics. Only fixed labels and bounded integers can leave a report."""

from html import escape
from pathlib import Path

from . import __version__


def glb_advice(data, zh):
    """Describe the Auto target. A geometry-only pass may still withhold the pair."""
    def tr(en, cn):
        return cn if zh else en

    if data["status"] == "ready":
        if not data["export_verified"]:
            return tr("Keep the original file. No copy was needed.",
                      "请保留原文件，无需使用副本。")
        if data["render_path"]:
            return tr("Use geometry.glb for the closed surface and render.glb for textures. Check appearance separately.",
                      "用 geometry.glb 检查闭合几何，用 render.glb 查看贴图。请另行核对外观。")
        return tr("Verified copy. Check the appearance of candidate.glb separately.",
                  "副本通过几何验收。请另行确认 candidate.glb 的外观。")

    stop = tr("No approved output. Do not deliver review files. ",
              "没有通过验收的输出。请勿交付复核文件。")
    details = data["details"]
    if "image_mime_mismatch" in details:
        return stop + tr("The image declaration disagrees with its bytes. Recheck with --fix-image-types.",
                         "贴图格式声明与实际内容不符。请加 --fix-image-types 重新检查。")
    if "fidelity_limit_exceeded" in details:
        return stop + tr("Inspect the faces over the shape limits before editing the original.",
                         "先检查超出保真限制的面，再决定如何调整源模型。")
    if "unpaired_boundary" in details:
        return stop + tr("Some edges remain open after matching positions. Check which openings are intentional.",
                         "按坐标配对后仍有开边。请确认哪些开口是设计需要。")
    if "grouped_vertex_defect" in details or "positions_nonmanifold" in details:
        return stop + tr("Inspect touching parts before welding coincident vertices.",
                         "先检查互相接触的部件，再决定是否焊接重合顶点。")
    if "self_intersections_fail" in details:
        return stop + tr("Inspect the intersecting faces and the local repair limits in the report.",
                         "请查看报告中的相交面及局部修复限制。")
    if (not data.get("geometry_copy") and data["indexed"]["boundary"]
            and not data["positions"]["boundary"]):
        return stop + tr("Possible split seams. To check a separate pair, run Auto with --geometry-copy in a new folder.",
                         "可能存在拆分的接缝。可在新目录用 Auto 加 --geometry-copy 检查独立副本。")
    return stop + tr("Review the flagged geometry and any incomplete checks in the report.",
                     "请在报告中查看标记的几何问题和未完成的检查。")


def _verdict(value):
    return value if value in ("ready", "needs_review", "failed") else "unknown"


def diagnostic_text(data):
    """Build the complete copyable text from scratch, never redact a serialized report."""
    lines = [f"Mesh Repair MCP {__version__}"]
    if "indexed" in data:
        auto = "glb_status" in data
        lines.append("GLB / " + ("Auto" if auto else "audit"))
        if data.get("geometry_copy"):
            lines.append("Original: " + _verdict(data.get("delivery_status")))
            lines.append("Geometry copy: " + _verdict(data["geometry_copy"].get("status")))
        else:
            lines.append("Geometry: " + _verdict(data.get("delivery_status")))
        stats = data["indexed"]
        keys = ("faces", "boundary", "nonmanifold", "duplicates", "degenerate")
    else:
        auto = True
        ext = Path(data["input_path"]).suffix.lower()
        lines.append({".obj": "OBJ", ".stl": "STL", ".npz": "NPZ"}.get(ext, "Mesh") + " / Auto")
        stats = data["before"]["topology"]
        keys = ("num_faces", "boundary_edges", "non_manifold_edges", "duplicate_faces", "degenerate_faces")
    if auto:
        lines.append("Auto: " + _verdict(data.get("status")))
        lines.append("Verified export: " + ("yes" if data.get("export_verified") is True else "no"))
    counts = []
    for label, key in zip(("faces", "boundary edges", "non-manifold edges", "duplicate faces", "degenerates"), keys):
        value = stats.get(key)
        if type(value) is int and 0 <= value <= 10**12:
            counts.append(f"{label}={value}")
    if counts:
        lines.append("Input: " + ", ".join(counts))
    return "\n".join(lines)


def feedback(data, tr):
    text = escape(diagnostic_text(data))
    label = tr("Optional diagnostic summary", "可选的诊断摘要")
    return f"""<div class="feedback">
<details><summary>{label}</summary>
<p>{tr("Review these counts before copying. Omit anything sensitive. Keep your file, full report and paths local.",
       "请先检查以下计数，再选择要复制的内容。请勿公开敏感信息、模型、完整报告或本地路径。")}</p>
<textarea readonly spellcheck="false" rows="7" aria-label="{label}" style="width:100%;box-sizing:border-box;padding:10px;font-size:14px">{text}</textarea>
</details>
<nav><b>{tr("Feedback on GitHub", "在 GitHub 反馈")}</b>
<a href="https://github.com/alphadl/mesh-repair-mcp/issues/new?template=mesh-report.yml" rel="noreferrer noopener">{tr("Report a mesh issue", "反馈网格问题")}</a>
<a href="https://github.com/alphadl/mesh-repair-mcp/issues/new?template=integration.yml" rel="noreferrer noopener">{tr("Share an integration", "分享接入案例")}</a>
<a href="https://github.com/alphadl/mesh-repair-mcp/issues/new?template=missing-tool.yml" rel="noreferrer noopener">{tr("Request a tool", "建议新增工具")}</a></nav>
<small>{tr("Issues are public. These links send no report data. Share a synthetic example only.",
           "反馈内容将公开展示。链接不会发送报告数据，请只分享合成示例。")}</small>
</div>"""
