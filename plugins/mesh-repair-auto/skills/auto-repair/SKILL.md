---
name: auto-repair
description: Check a local static GLB, STL, geometry NPZ or plain triangle OBJ, or repair it conservatively and return an HTML report and a verified copy when possible. 用户要求检查、清理或修复本地静态 GLB、STL、NPZ 或纯三角面 OBJ 网格，或生成检查报告时使用。只检查时保留原件且不写文件。
---

# Repair a mesh in one request / 一句话修复网格

Use the tools from `mesh-repair-auto`. Match the user's language. A clear
request to repair one identifiable file is enough to proceed.

For a short English or Chinese plate drawing, call `mesh_check` with
`requirements` alone before inspecting geometry. Clarify `needs_review`.
Keep the returned plan and ID with the caller. Use `plan` and
`expected_plan_id` on every export. Never derive target values from
the output. If the user requested CAD correction, apply only confirmed
source changes from `cad_corrections` to a new revision in the CAD client,
export and recheck once. If it still fails, report the discrepancy.

| Example request / 用户示例 | Tool | Arguments beyond the input |
| --- | --- | --- |
| Fix part.stl and keep the original. | `mesh_auto_repair` | `{"mode":"repair","language":"en"}` |
| 帮我修复 part.stl，保留原件。 | `mesh_auto_repair` | `{"mode":"repair","language":"zh"}` |
| Just check part.stl. | `mesh_check` | `{}` |
| 只检查 part.stl，不要修改。 | `mesh_check` | `{}` |
| Save an inspection report for part.stl without repairing it. | `mesh_auto_repair` | `{"mode":"inspect","language":"en"}` |
| 给 part.stl 生成一份检查报告，别修复。 | `mesh_auto_repair` | `{"mode":"inspect","language":"zh"}` |

## Static GLB / 静态 GLB

For authorized GLB crossing repair, use `mesh_auto_repair` with
`untangle=true`. It includes a separate geometry copy. For exact seam
reconstruction without position edits, use `geometry_copy=true` alone.
Add `fix_image_types=true` when asked to correct JPEG/PNG declarations.
If the solver is missing, explain that the server needs the optional
`mesh-repair-mcp[untangle]` installation. Never discard UVs to work around it.
Only return the closed `output_path` and visual `render_path` when
`status=ready` and `export_verified=true`. Otherwise report the blockers
and report path. Keep the source unchanged. Do not apply CAD constraints
or references to GLB. 用户要求修复静态 GLB 自交时启用 `untangle=true`。
仅在验收通过后交付两份副本。复核文件不得当成成品。

## Choose the file and checks / 确认文件与检查项

- Resolve `input_path` against the user's project. Pass absolute paths. If the
  file is missing or multiple files match, ask which file to use. Never
  overwrite the source. Omit `output_dir` unless the user specifies a new,
  unused directory for the results.
- Use `profile="solid"` for a closed part and `profile="surface"` for an
  intentionally open sheet. Do not treat a damaged solid as a surface to pass.
- If the user supplies a requirements JSON file, read it and pass its object
  as `acceptance`. Use only explicit targets, units and tolerances. Never
  infer required dimensions from the mesh. STL has no unit metadata.
  Without requirements, explain which design checks remain untested.
  未给设计要求时只报告几何检查结果，不从现有零件推测目标尺寸或公差。
- Read-only questions and ambiguous repair intent use `mesh_check` only.
  只检查时仅调用 `mesh_check`。只有明确要求保存报告时，才用 `inspect` 写入报告。
- Default to cleanup and face orientation. Do not infer design intent, remesh
  or relax checks. Keep an approved independent reference in `reference_path`
  across comparisons and repairs. Set `restore_missing=true` only if the user
  explicitly requests missing faces restored from that reference. Never use
  the input itself. 默认不补孔。只有用户明确要求按核准参考件补回缺面时才开启补面。

## Return the evidence / 交付结果

For an inspection, report the file, verdict, measured values and limits from
`mesh_check` and stop. For an authorized cleanup of duplicate or degenerate
faces or inconsistent winding, use `mesh_auto_repair` with the original
absolute path, profile and constraints. If the check includes a
`repair_option`, verify its name and arguments against the request first.
Keep the source unchanged. An option alone never authorizes a write.
检查结果中的修复建议不代表用户授权。仅在明确要求修复时执行，并沿用原验收条件。

For `mesh_auto_repair`, report `status`, `reason`, `operations` and the
relevant before/after measurements. Link the returned HTML `report_path` and
JSON `json_path`. Give a mesh link only if `status` is `ready`, `export_verified` is true and
`output_path` is present. Otherwise state that no verified copy was produced.
For `already_ready`, say that the original passed and no copy was needed.
If a tool fails, explain the error without inventing file paths.

说明原件是否保留、实际改动、复验结果与未检查项。仅在导出复验通过且有输出路径时
交付副本。Never promise printability, fit or compliance beyond the checks run.
