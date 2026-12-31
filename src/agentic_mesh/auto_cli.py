"""Human and machine interfaces to a local one-step review."""

import json
from pathlib import Path
import sys
from zipfile import BadZipFile


def add_auto_parser(commands):
    auto = commands.add_parser(
        "auto",
        help="Check, conservatively repair and generate an offline visual report",
    )
    auto.add_argument(
        "input", type=Path, help="Static GLB, STL, plain triangle OBJ or geometry NPZ"
    )
    auto.add_argument(
        "--out-dir",
        type=Path,
        help="New directory, defaults to <stem>-review beside the source",
    )
    from .drawing_cli import drawing_options

    drawing_options(auto)
    auto.add_argument(
        "--reference", type=Path,
        help="Independent approved STL, geometry NPZ or plain triangle OBJ for comparison",
    )
    auto.add_argument(
        "--restore-missing", action="store_true",
        help="Allow adding missing faces from an exactly matching closed --reference only",
    )
    auto.add_argument("--geometry-copy", action="store_true",
                      help="GLB only. Verify a separate closed geometry and render pair")
    auto.add_argument("--untangle", action="store_true",
                      help="GLB only. Allow bounded local crossing repair on a copy. Implies --geometry-copy")
    auto.add_argument("--fix-image-types", action="store_true",
                      help="With a GLB pair, correct verified JPEG/PNG declarations on a copy")
    auto.add_argument("--profile", choices=("solid", "surface"), help="CAD profile (default solid, unavailable for GLB)")
    auto.add_argument(
        "--inspect-only",
        action="store_true",
        help="Write reports without trying a repair",
    )
    auto.add_argument(
        "--lang",
        choices=("zh", "en"),
        default="en",
        help="Language for the HTML report and console",
    )
    auto.add_argument(
        "--json", action="store_true", help="Print the full machine-readable record"
    )


def summary(data):
    if data.get("questions"):
        return "needs_review\n" + "\n".join(data["questions"])
    zh = data["language"] == "zh"
    labels = {
        "inspection": ("Inspection only", "仅检查，未修改模型"),
        "already_ready": ("No repair needed", "已通过本次检查，无需修复"),
        "repaired": ("Saved copy verified", "修复副本已回读并复验"),
        "repair_blocked": ("Repair needs review", "修复受阻，请人工复核"),
        "checks_failed": ("Review failed checks", "请查看未通过的检查项"),
        "checks_incomplete": ("Checks need review", "检查未完成，请人工复核"),
        "export_failed": ("Could not save a verified copy", "无法保存已验证的副本"),
        "export_mismatch": ("Readback failed verification", "导出回读复验未通过"),
    }
    status = data["status"]
    heading = labels[data["reason"]][int(zh)]
    lines = [f"{status}  ·  {heading}"]
    if data["scope"] == "geometry_only":
        lines.append(
            "仅检查网格几何，未核对图纸要求。"
            if zh
            else "Geometry only. Drawing requirements were not supplied."
        )
    else:
        lines.append(
            "仅覆盖声明的验收要求和几何检查。"
            if zh
            else "Covers geometry and the supplied requirements only."
        )
    result = data["after"] or data["before"]
    holes = result["checks"].get("holes", {})
    actual = holes.get("measured_spacing")
    target = data["acceptance"].get("expected_hole_spacing", {}).get("distance")
    if actual is not None and target is not None:
        tolerance = holes["spacing_tolerance"]
        verdict = holes["spacing_status"]
        label = {"pass": "通过", "fail": "未通过"}.get(verdict, "待复核") if zh else verdict
        value = f"{actual:.7g} / {target:.7g} ± {tolerance:.7g}  (Δ {actual - target:+.6g})"
        if verdict == "fail":
            excess = holes["spacing_error"] - tolerance
            label += ("，超出公差 " if zh else ", over limit by ") + f"{excess:.5g}"
        lines.append(
            ("实测孔距 / 目标孔距  " if zh else "Measured / required spacing  ")
            + value + "  ·  " + label
        )
    for key in ("failed_checks", "unknown_checks"):
        if result[key]:
            label = (
                ("未通过" if key == "failed_checks" else "未确认")
                if zh
                else key.replace("_", " ").capitalize()
            )
            lines.append(label + "  " + ", ".join(result[key]))
    if data.get("restoration"):
        lines.append(("按参考模型补面  " if zh else "Faces restored from reference  ")
                     + str(data["restoration"]["restored_faces"]))
    if data.get("details"):
        lines.extend(data["details"])
    if data["output_path"]:
        lines.append(("副本  " if zh else "Copy  ") + data["output_path"])
    else:
        lines.append(
            "未输出新模型，原件保留。"
            if zh
            else "No new mesh. The original is unchanged."
        )
    lines.append(("报告  " if zh else "Report  ") + data["report_path"])
    lines.append("JSON  " + data["json_path"])
    return "\n".join(lines)


def run_auto(options, read_contract):
    from mesh_repair_advanced.auto_repair import auto_repair
    from .drawing_cli import read_drawing

    # Console output can contain Unicode paths, Chinese labels and measured deltas.
    if not sys.stdout.isatty() and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    try:
        glb_options = dict(geometry_copy=options.geometry_copy, untangle=options.untangle,
                           fix_image_types=options.fix_image_types)
        if options.input.suffix.lower() == ".glb":
            from .glb_demo import review

            if options.reference is not None or options.restore_missing:
                raise ValueError("Reference comparison and restoration are unavailable for GLB")
            if any(value is not None for value in (
                options.contract, options.plan, options.requirements, options.expect_plan_id, options.profile
            )):
                raise ValueError("GLB Auto cannot verify CAD constraints or --profile. Use an STL for drawing checks.")
            return review(options.input, options.out_dir, lang=options.lang,
                          repair=not options.inspect_only, as_json=options.json, **glb_options)
        if any(glb_options.values()):
            raise ValueError("--geometry-copy, --untangle and --fix-image-types require a GLB input")
        data = auto_repair(
            options.input,
            output_dir=options.out_dir,
            reference_path=options.reference,
            restore_missing=options.restore_missing,
            **read_drawing(options, read_contract),
            profile=options.profile or "solid",
            mode="inspect" if options.inspect_only else "repair",
            language=options.lang,
        )
        print(
            json.dumps(data, allow_nan=False, indent=2)
            if options.json
            else summary(data)
        )
        return {"ready": 0, "failed": 1, "needs_review": 3}[data["status"]]
    except (
        ValueError,
        TypeError,
        OSError,
        RuntimeError,
        OverflowError,
        BadZipFile,
    ) as exc:
        if options.json:
            print(json.dumps({"status": "error", "error": str(exc)}))
        else:
            print(str(exc), file=sys.stderr)
        return 2
