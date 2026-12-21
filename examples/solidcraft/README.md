# Check a SolidCraft export against a drawing

A mounting plate has two holes. Each center can move 0.05 mm and the distance between the centers must be 40.00 ± 0.05 mm. Move each hole outward by 0.04 mm and both centers still pass. The spacing is now 40.08 mm.

[Watch the 24-second replay](https://liamding.cc/mesh-repair-mcp/solidcraft/) · [Download the designs, STLs and reports](https://liamding.cc/mesh-repair-mcp/solidcraft/plate-replay.zip) · [Set up Send to App](https://github.com/alphadl/mesh-repair-mcp/tree/main/examples/solidcraft/desktop) · [Install the optional report panel](https://github.com/alphadl/mesh-repair-mcp/tree/main/examples/solidcraft/plugin)

## Run both MCP servers locally

Install [SolidCraft CLI 0.68.0](https://github.com/tangency-labs/solidcraft/releases/tag/v0.68.0) for your platform and put `solidcraft-cli` on PATH. Activate a Python 3.10+ environment and start in the repository root or the unpacked replay folder.

```sh
python -m pip install mesh-repair-mcp==0.6.0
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
solidcraft-cli run examples/solidcraft/build.json --save offset.sc --out offset.stl
mesh-repair check offset.stl --contract examples/cad/plate.json --json
```

```sh
solidcraft-cli run --in offset.sc --param "pitch=40 mm" --save nominal.sc --out nominal.stl
mesh-repair check nominal.stl --contract examples/cad/plate.json --json
```

For automation, use the individual check's exit code. Only 0 passes. Code 1 means a failed check, 2 an error and 3 incomplete coverage. [GitHub Action](https://github.com/marketplace/actions/mesh-repair-mcp-stl-check?version=action-v1.0.0) · [Measurement limits](https://github.com/alphadl/mesh-repair-mcp/blob/main/docs/cad.md)

## Compare two tessellations

The default 0.68.0 STL exports for this design have nine distinct Z levels. Mesh Repair MCP 0.6.0 checks the full straight walls and both outlines. The 0.5.0 checker returned `needs_review` for this case. Use a fresh output path for the optional compact export.

```sh
python examples/solidcraft/replay.py compact-run --compact
```

| SolidCraft export | Triangles, offset / nominal | Z levels | Measured spacing and verdict |
| --- | --- | --- | --- |
| Default | 2,956 / 2,870 | 9 | 40.08 mm failed → 40.00 mm ready |
| Compact flat faces | 340 / 340 | 2 | 40.08 mm failed → 40.00 mm ready |

The video illustrates the compact mesh. Measure each export independently. Tessellation can vary across versions and platforms. The example uses two regular 40-sided through-openings inscribed in 5 mm circles. The fitted diameter is 5 mm. The width across opposite flats is about 4.985 mm. [Check pin clearance separately](../build123d/README.md) if fit matters.

For SolidCraft's analytic `solid.hole` command, the [cylinder sampling checks](../../docs/cad.md) can measure nominal bores on a differently triangulated wall. In a separate test the default mesh still had unresolved self-intersection candidates. A new export using `--flat-faces compact --curved-faces chord` resolved that test. The setting change creates a different file that must be checked independently.

A valid solid can still violate the drawing. Likewise, additional Z levels alone cannot establish that the walls are straight. Angled, blind, stepped, chamfered and irregularly triangulated holes may still need review. A passing verdict only covers the supplied requirements and the exact file measured.

## 中文复现

先运行上面的双 MCP 脚本。两个孔分别向外偏移 0.04 毫米，单孔合格，孔距超出上限 0.03 毫米。把 SolidCraft 设计的孔距参数改为 40 毫米，重新导出并按同一份图纸复验。此例用内接正四十边形近似圆孔。0.6.0 已支持该板件的九层默认网格和两层紧凑网格。盲孔、台阶孔、斜孔和几何无法确认的孔仍需复核。只对实际检查过的文件和已声明的要求作结论。

Independent community example. Tested on macOS arm64 with SolidCraft CLI 0.68.0 and Mesh Repair MCP 0.6.0.
