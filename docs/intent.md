# Keep the drawing fixed while the CAD changes

Ask for the drawing **before** generating a part. Mesh Repair MCP 0.10.0
can turn a short English or Chinese plate request into explicit checks.
Planning runs locally and reads no mesh. Review the extracted values and
keep the original plan ID for every revision.

## Try it in a terminal

Run in a new folder with `mesh-repair` installed. Make the plan first.

```sh
mesh-repair plan '60 x 40 x 6 mm mounting plate, two 5 mm through holes, centers (-20,0) and (20,0) mm, spacing 40 mm, tolerance ±0.05 mm.' --out drawing.plan.json
```

Inspect `plan.acceptance` in the response. The saved file is the plan
object itself. Expect a 60 × 40 × 6 bounding box and two Ø5 through-holes
40 mm apart. The stated tolerance applies to the extents, XY center
distances, diameters and spacing.

Generate two revisions using the built-in fixtures and inspect the one
with a shifted hole.

```sh
mesh-repair cad-demo --generate-only --out plate-check
mesh-repair auto plate-check/offset.stl --plan drawing.plan.json --inspect-only
```

Expect exit code 1. Open the HTML report beside the STL in
`offset-review`. The measured 40.50 mm is 0.45 mm above the upper
limit. For a real model, correct the right hole in CAD and export a **new**
file. The nominal fixture illustrates that next revision.

```sh
mesh-repair check plate-check/nominal.stl --plan drawing.plan.json --json
```

Expect `ready` at 40.00 mm. Both commands also accept
`--expect-plan-id HEX`, where HEX is the original `plan.id`. Record that
ID outside the editable project when the agent can change files.
Changing the wording makes a new plan, even when the numbers match.

For a single inspection, pass the original request with `--requirements`
instead of a plan. Use one of `--plan`, `--requirements` or the existing
[JSON contract](cad.md#express-the-design-requirements).

## Correct one CAD revision automatically

Use the saved two-hole plan from above. Deliberately set the right hole to X = 20.5 mm.

```sh
mesh-repair plate-loop --plan drawing.plan.json --right-x 20.5 --out run-01
```

Each revision has its own parameters, OpenSCAD description, STL and inspection report. Read `run-01/trace.json` for both measurements, report paths, input hashes and the shared plan ID. The loop changes only flagged bore parameters in a fresh revision. It retries at most once. A second failure leaves `output_path` empty. A passing first attempt requires no retry.

For a subtler failure save this JSON as `start.json` and replace `--right-x 20.5` with `--initial start.json` in a **new** output directory.

```json
{"centers":[[-20.04,0],[20.04,0]],"diameters":[5,5]}
```

Both centers are within 0.05 mm of nominal, yet the 40.08 mm pitch violates the stated spacing tolerance. Keep the explicit spacing check to catch it.

The built-in generator requires a centered rectangular plate with two bores strictly inside it and separated along X. You can select `--engine openscad` with the OpenSCAD executable on PATH or `--engine build123d` or `--engine cadquery` with the corresponding Python package installed in the same environment. The CLI generates its own recipe. It never runs a supplied CAD script.

## 用中文固定验收条件

在新目录中先生成计划，再检查导出件。

```sh
mesh-repair plan '60×40×6 毫米安装板，两个直径 5 毫米的通孔，孔心 (-20,0) 和 (20,0) 毫米，孔距 40 毫米，公差 ±0.05 毫米。' --out drawing.plan.json
```

如果只说「帮我生成一个长60、宽40、高6毫米的安装板，两个直径5毫米的孔，孔距40毫米，误差不能超过0.05毫米，完成后自动验收。」，系统会返回 `needs_review`。孔距无法确定两个孔心的位置，孔的类型也需要确认。补上两个孔心的 XY 坐标，并明确是否为沿 Z 轴的圆形通孔。不要从待验收的 STL 反推目标。

核对并保存原始 `plan.id`。修改 CAD 后导出一个新文件，使用同一份计划和原始 ID 复验。仅要求长宽高时，验收范围不包含孔位、孔径或孔距。

## Use an MCP client

1. Call `mesh_check` with the original text in `requirements` and no
   input path. A `planned` response contains `plan` and its `id`. If
   `needs_review` is returned, resolve the questions before proceeding.
2. Give the CAD agent the reviewed requirements. Keep the original plan
   and ID with the caller.
3. After export, send the absolute `input_path`, original `plan` object
   and `expected_plan_id` to `mesh_check` for a read-only verdict or
   `mesh_auto_repair` with `mode="inspect"` for files and a report.
   Use the complete plan, including the original wording.
4. Keep the ID fixed when rechecking the next export. A changed ID is
   a reason to stop and recheck the request with the drawing owner.

## Supported language and limits

- One solid in **millimetres**. STL carries no units. Confirm the export
  scale and coordinate axes in the CAD program. State the unit explicitly.
- Use positive X × Y × Z extents, for example `60 x 40 x 6 mm`, or
  `长60、宽40、高6毫米`. Extents measure the bounding box. They say
  nothing about translation, the exact outline or material.
- Use a single absolute tolerance, for example `tolerance ±0.05 mm` or
  `公差 0.05 毫米`. Supply separate tolerances via JSON.
- Optionally declare **two equal, round Z through-holes** in a flat
  plate. Give one diameter and both XY centers in model coordinates.
  Declare the spacing to check it independently. The verifier never
  derives an extra spacing target from the centers.
- Use up to 2,048 characters and plain decimal numbers. Unsupported or
  repeated clauses, mixed units, inconsistent targets and incomplete
  hole descriptions require review. No partial contract is issued.
  Use [explicit checks](cad.md) for other supported geometry. Review
  constraints outside the verifier's coverage separately, including
  blind holes, threads, material and assembly fit.
