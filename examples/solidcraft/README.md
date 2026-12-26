# Check a SolidCraft export against a drawing

A mounting plate has two holes. Each center can move 0.05 mm and the distance between the centers must be 40.00 ± 0.05 mm. Move each hole outward by 0.04 mm and both centers still pass. The spacing is now 40.08 mm.

[Watch the 24-second replay](https://liamding.cc/mesh-repair-mcp/solidcraft/) · [Download the designs, STLs and reports](https://liamding.cc/mesh-repair-mcp/solidcraft/plate-replay.zip) · [Set up desktop checks](https://github.com/alphadl/mesh-repair-mcp/tree/main/examples/solidcraft/desktop) · [Install the optional report panel](https://github.com/alphadl/mesh-repair-mcp/tree/main/examples/solidcraft/plugin)

**First run.** [Get the desktop setup ZIP](https://liamding.cc/mesh-repair-mcp/solidcraft/mesh-repair-view-setup.zip), extract it and [run the installer](desktop/). The local start page links both checked STL reports, shows the folder to grant to the optional Workshop panel and includes a sample MCP client configuration. You can compare results before configuring Send to App.

## Try the editable plate

Open the [Workshop model](https://workshop.solidcraft.io/model/alphadl/parametric-two-hole-mounting-plate) by @alphadl ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)). Set `pitch` to 40.08 mm, export an STL, then set it to 40.00 mm and export a second STL. Check each file against the same drawing.

To try the saved exports, install the [desktop viewer](https://github.com/alphadl/mesh-repair-mcp/tree/main/examples/solidcraft/desktop) and run either command from the extracted [example ZIP](https://liamding.cc/mesh-repair-mcp/solidcraft/plate-replay.zip). The offset part should fail with exit code 1. The nominal part should pass with exit code 0.

```sh
mesh-repair-view --contract=plate.json offset.stl
mesh-repair-view --contract=plate.json nominal.stl
```

**macOS, SolidCraft 0.68.0** · In our desktop test, **Send to App** left the program field empty and added the launcher as a custom slicer. If you still see `<program>`, stop selecting it and use the commands above. See [how to remove the accidental entry](https://github.com/alphadl/mesh-repair-mcp/tree/main/examples/solidcraft/desktop#macos-picker-workaround) and [upstream PR #35893](https://github.com/tangency-labs/solidcraft/pull/35893).

With the [Workshop panel](https://workshop.solidcraft.io/plugin/alphadl/mesh-check-viewer) installed, choose **Mesh Check Viewer: refresh** on the **Model** ribbon, then click **Run** in **View STL report**. After each new check, click **Refresh report**. Choose **Details** and scroll down for individual hole measurements.

## Run both MCP servers locally

Install [SolidCraft CLI 0.68.0](https://github.com/tangency-labs/solidcraft/releases/tag/v0.68.0) for your platform and put `solidcraft-cli` on PATH. Activate a Python 3.10+ environment and start in the repository root or the unpacked replay folder.

```sh
python -m pip install mesh-repair-mcp==0.10.0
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

For automation, use the individual check's exit code. Only 0 passes. Code 1 means a failed check, 2 an error and 3 incomplete coverage. [GitHub Actions step for these exports](https://github.com/alphadl/mesh-repair-mcp#check-an-stl-in-github-actions) · [Measurement limits](https://github.com/alphadl/mesh-repair-mcp/blob/main/docs/cad.md)

## Compare two tessellations

[Compare volume, bounds and hole spacing](SCX.md) on the four saved exports with a standalone Python check. Both offset plates pass the whole-body tolerances and fail the spacing check.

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

可直接打开 [Workshop 双孔安装板](https://workshop.solidcraft.io/model/alphadl/parametric-two-hole-mounting-plate) 调整 `pitch`，也可以运行上面的双 MCP 脚本。两个孔分别向外偏移 0.04 毫米，单孔合格，孔距超出上限 0.03 毫米。把 SolidCraft 设计的孔距参数改为 40 毫米，重新导出并按同一份图纸复验。此例用内接正四十边形近似圆孔。0.6.0 已支持该板件的九层默认网格和两层紧凑网格。盲孔、台阶孔、斜孔和几何无法确认的孔仍需复核。只对实际检查过的文件和已声明的要求作结论。

macOS 上实测 SolidCraft 0.68.0 时，选择程序后仍显示 `<program>`，程序被误加为自定义切片器。遇到此情况请勿重试。展开 **Send to Slicer**，将鼠标悬停在误加的临时条目上，核对路径后按 **Delete** 移除。直接运行上面的 `mesh-repair-view` 命令检查实际 STL。在 **Model** 功能区点 **Mesh Check Viewer: refresh**，再在 **View STL report** 窗口点 **Run**。每次复验后点 **Refresh report**，选择 **Details** 并向下滚动查看完整数据。[上游 PR #35893](https://github.com/tangency-labs/solidcraft/pull/35893)

Independent community example. Tested on macOS arm64 with SolidCraft CLI 0.68.0 and Mesh Repair MCP 0.6.0.
