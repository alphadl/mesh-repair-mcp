# Check a SolidCraft export against a drawing

A mounting plate has two holes. Each center can move 0.05 mm and the distance between the centers must be 40.00 ± 0.05 mm. Move each hole outward by 0.04 mm and both centers still pass. The spacing is now 40.08 mm.

[Watch the 24-second replay](https://liamding.cc/mesh-repair-mcp/solidcraft/) · [Download the designs, STLs and reports](https://liamding.cc/mesh-repair-mcp/solidcraft/plate-replay.zip) · [Set up Send to App](https://github.com/alphadl/mesh-repair-mcp/tree/main/examples/solidcraft/desktop) · [Install the optional report panel](https://github.com/alphadl/mesh-repair-mcp/tree/main/examples/solidcraft/plugin)

## Run both MCP servers locally

Install [SolidCraft CLI 0.68.0](https://github.com/tangency-labs/solidcraft/releases/tag/v0.68.0) for your platform and put `solidcraft-cli` on PATH. Activate a Python 3.10+ environment and start in the repository root or the unpacked replay folder.

```sh
python -m pip install mesh-repair-mcp==0.5.0
python examples/solidcraft/replay.py plate-run
```

Use a new output directory for each run. The script starts two local MCP servers over stdio. It needs no API key or running CAD window. SolidCraft builds the [parameterized design](build.json), saves a design copy and exports an STL. Mesh Repair calls `mesh_check` on the STL using the [fixed drawing](../cad/plate.json). The script verifies the first failure, changes only `pitch` in SolidCraft and checks a fresh export against the original drawing.

| File | X coordinates of the centers (mm) | Individual checks | Spacing | Verdict |
| --- | --- | --- | --- | --- |
| offset.stl | −20.04, +20.04 | Both pass | 40.08 mm | failed |
| nominal.stl | −20.00, +20.00 | Both pass | 40.00 mm | ready |

Open either `.sc` file in SolidCraft to edit the parameter. Each `.json` report contains the fitted measurements under `checks.holes`. The trace records both server versions and SHA-256 digests of the drawing and STL files. The download uses relative paths in the reports. The replay succeeds only when **both** verdicts and the measured values match the example.

## Use the CLI instead

The same design works without an MCP client. Run these commands from the repository root in a clean checkout. The first check should exit with code 1. Run the second pair separately if your shell stops on an error.

```sh
solidcraft-cli run examples/solidcraft/build.json --save offset.sc --out offset.stl --flat-faces compact
mesh-repair check offset.stl --contract examples/cad/plate.json --json
```

```sh
solidcraft-cli run --in offset.sc --param "pitch=40 mm" --save nominal.sc --out nominal.stl --flat-faces compact
mesh-repair check nominal.stl --contract examples/cad/plate.json --json
```

For automation, use the individual check's exit code. Only 0 passes. Code 1 means a failed check, 2 an error and 3 incomplete coverage. [GitHub Action](https://github.com/marketplace/actions/mesh-repair-mcp-stl-check?version=action-v1.0.0) · [Measurement limits](https://github.com/alphadl/mesh-repair-mcp/blob/main/docs/cad.md)

## Why export settings matter

This 60 × 40 × 6 mm fixture uses two regular 40-sided openings inscribed in 5 mm circles. The fitted diameter is 5 mm. The width across opposite flats is about 4.985 mm. Check pin clearance separately if fit matters.

The compact flat-face export gives 340 triangles and two height levels. The 0.5.0 through-hole check needs matching vertical walls between two planes. Try the default tessellation as a control.

```sh
solidcraft-cli run --in nominal.sc --out default.stl
mesh-repair check default.stl --contract examples/cad/plate.json --json
```

SolidCraft 0.68.0 added intermediate vertices on this design. The default STL returned `needs_review` for holes. The compact export's result applies only to that export. Never approve a different file on its behalf. For an arbitrary model, omit the example contract for a basic solid check or supply the actual drawing requirements.

## 中文复现

从仓库根目录或解压目录运行上面的双 MCP 脚本。它先检查原始 STL，再把 SolidCraft 设计的孔距参数从 40.08 mm 改到 40.00 mm，重新导出并按同一份图纸复验。两个孔的中心各偏移 0.04 mm 时，单孔合格，合计孔距超出上限 0.03 mm。这里的圆孔用正四十边形近似。默认网格若引入中间高度的顶点，孔距检查会要求人工复核。通过结论只对实际检查过的文件和已声明的要求有效。

Independent community example. Tested on macOS arm64 with SolidCraft CLI 0.68.0 and Mesh Repair MCP 0.5.0.
