# Mesh Repair MCP for Blender

Inspect the active object's base mesh and fix inconsistent face winding on a separate copy. This Blender extension runs entirely in Blender. It needs no external Python, package installation, MCP client or network access. For CAD dimensions, file delivery checks or agent-controlled edits, use the [full project](../README.md).

## Vertex links in 0.2.0

Inspect compares vertex links on the source polygons by index and by exact
local XYZ coordinates. In one mesh with two closed cubes touching at a
corner, separate IDs give zero bad links. Grouping reveals one bad link.
The panel and JSON include newly affected locations as a count. Grouping
is read-only. Zero-area faces are excluded from these link counts. A polygon
with repeated grouped corners leaves that view unknown and blocks copying.
The separate Blender count retains native BMesh checks including loose vertices.

## Install and try it

[Download the Blender extension · 0.2.0 ZIP](https://liamding.cc/mesh-repair-mcp/blender/mesh_repair_mcp-0.2.0.zip)

1. In Blender 4.3 or newer, open **Edit → Preferences → Add-ons**. Use the menu in the upper right, choose **Install from Disk**, select `mesh_repair_mcp-0.2.0.zip` and enable **Mesh Repair MCP**. Keep the ZIP intact. If you downloaded a GitHub Actions artifact, extract the outer artifact first.
2. Try a disposable cube. Enter **Edit Mode**, switch to face selection, select just one face, then choose **Mesh → Normals → Flip**. Return to **Object Mode**.
3. In the 3D Viewport press **N**, open **Mesh Repair** and click **Inspect**. The cube should show four winding conflicts and one face to flip.
4. Click **Fix Winding on Copy**. The extension inspects the current mesh again. The new object ends in `_Winding` or a numbered variant. The panel should show four conflicts falling to zero. The original stays visible and selected as before.
5. Hide the original and unhide the candidate in the Outliner to compare using the **Face Orientation** overlay. The candidate is hidden in the current view layer and excluded from rendering by default. Save a new file if you want to keep it. Undo removes the new object.

**No visible change?** Check the last result in the sidebar. If it lists a candidate, search the Outliner for its name and click the eye icon. If the source uses animation, constraints or modifiers, inspection still works on the base mesh but the extension skips the copy. A mesh with correct winding needs no copy.

**Copy Counts as JSON** puts the last inspection's counts and Blender version on the clipboard. The panel shows the last inspection. Inspect again after edits. The JSON excludes names, paths, coordinates and textures. Review the data before [sharing a case](https://github.com/alphadl/mesh-repair-mcp/issues/new?template=integration.yml).

## 中文快速上手

0.2.0 分别按原索引和完全相同的局部 XYZ 坐标检查面片的顶点邻域。两个封闭立方体在同一个网格中仅角点接触时，独立索引下没有非流形顶点，只读分组后会检测出一个。面板和 JSON 同时显示新增数量。邻域检查忽略零面积面。分组后若同一多边形出现重复角点，该视图显示未完成，并阻止生成副本。Blender 原有的独立检查保持不变。

[下载 Blender 插件 · 0.2.0 安装包](https://liamding.cc/mesh-repair-mcp/blender/mesh_repair_mcp-0.2.0.zip)

1. 在 Blender 4.3 或更新版本的「编辑 → 偏好设置 → 插件」中，从右上角菜单选择「从磁盘安装」，选中 `mesh_repair_mcp-0.2.0.zip` 并启用。无需安装 Python、启动 MCP 服务或联网。
2. 在测试立方体的编辑模式下仅选中一个面，用「网格 → 法向 → 翻转」反转它。切回物体模式，按 **N** 打开 **Mesh Repair**，点击「中文」切换界面。
3. 「检查网格」应显示 4 条朝向冲突边和 1 个需翻转的面。点击「在副本上修复面朝向」后，冲突应降至 0。原物体及共享同一网格的其他实例保持不变。
4. 在大纲视图隐藏原物体，显示名称带有 `_Winding` 的副本，用「面朝向」叠加显示进行对比。副本默认不参与渲染。需要保留时请另存文件。
5. 结果只反映最近一次检查。编辑后请重新检查。可复制 JSON 计数，确认没有敏感信息后再公开分享。

**没有看到变化？** 若面板已显示副本名称，在大纲视图中搜索此名称并点击眼睛图标。带动画、约束或修改器的物体可以检查基础网格，无法直接生成修复副本。若面朝向已经正确，也不会创建副本。

检查针对局部坐标中的基础网格，未计算修改器效果。只对单个封闭、可定向的三角面或四边面壳体尝试修复面朝向。开口、镜像变换、形态键等情况需人工复核。工具不填洞、不焊接、不判断自相交、尺寸公差或可打印性。

## What the checks cover

- Inspection counts face components connected by shared edges, boundary and wire edges, edges with more than two incident faces, non-manifold vertices, repeated face vertex sets, zero-area polygons and conflicting manifold edge directions. It reads local coordinates before modifiers. Work on a smaller part if the mesh exceeds 600,000 vertices, edges or face corners.
- Face repair uses Blender's temporary BMesh normal recalculation and chooses the positive signed volume orientation for one closed, orientable triangle or quad shell. Open surfaces, multiple shells, degenerate or repeated faces, ambiguous volumes and non-manifold geometry remain for review. An intentional opening stays open.
- Repair also declines mirrored or singular transforms, linked or overridden data, modifiers, shape keys, custom normals, unsupported corner attributes, animation data, constraints and rigid bodies. Other objects sharing the mesh keep their original data.
- Only corresponding faces are reversed on a separate mesh. Before linking the copy, the extension checks vertex positions, polygon correspondence, UVs per face corner, material assignments, smoothing flags and the resulting winding. It does not certify self-intersections, dimensions, printability or suitability for a particular use.

## License · 许可

The standalone extension in [`mesh_repair_mcp/`](mesh_repair_mcp/) and its installable ZIP use the [GNU General Public License, version 3 or later](mesh_repair_mcp/LICENSE). The main Mesh Repair MCP project, CLI and server retain the [MIT license](../LICENSE).

仅独立的 Blender 扩展目录 `blender/mesh_repair_mcp/` 及其安装包采用 GPL-3.0-or-later。主项目、命令行工具和 MCP 服务器继续采用 MIT 许可。

## Build and check

From the repository root with Python 3.11+ and Blender on PATH, run

```sh
python3 blender/build.py --test --out dist/blender
```

Use `--blender /path/to/blender` to choose a specific executable. The build uses Blender's own extension packager and validator. With `--test`, it installs the ZIP into a temporary user profile, invokes the actual operators in background mode, exercises refusal and rollback cases, saves a temporary scene and reopens it. [CI](../.github/workflows/blender-extension.yml) uses Blender 4.3.2 on Linux.

## Reproduce the viewport comparison

[See the gear in Blender](https://liamding.cc/mesh-repair-mcp/blender/) · [Run the capture workflow](https://github.com/alphadl/mesh-repair-mcp/actions/workflows/blender-preview.yml)

In GitHub Actions, choose **Capture native Blender comparison → Run workflow**. Download the `blender-viewport-preview` artifact from the completed run. It includes a sidebar view (`preview.png`), a cover (`cover.png`) and the measured counts for each image in the matching JSON file. The workflow checks the images and the geometry. Pixel colors can vary across graphics drivers.

The [fixture](preview.py) reverses 124 faces on a procedural 1,536-quad gear. Blender's installed extension counts 86 winding conflicts on the original and zero on the review copy. The run uses a disposable Blender profile and a fresh virtual X display for each view. The script is outside the installable ZIP. Run it only through the [isolated capture steps](../.github/workflows/blender-preview.yml).

在 GitHub Actions 中运行 **Capture native Blender comparison**，完成后下载 `blender-viewport-preview`。压缩包内含带侧栏的视图、封面及各自的 JSON 实测记录。示例齿轮保留了全部 1,536 个四边面，副本修正了 124 个面的朝向，冲突边从 86 条降到 0 条。截图在临时配置和独立虚拟显示器内生成。请勿在个人 Blender 会话中运行截图脚本。
