# 让建模助手检查导出的 STL

[在线修复 STL](https://liamding.cc/mesh-repair-mcp/playground/?lang=zh) · [六份 CAD 导出报告](https://liamding.cc/mesh-repair-mcp/integrations/zh.html) · [30 个合成样本的评测](https://liamding.cc/mesh-repair-mcp/benchmark/?lang=zh)

一个零件可以完全闭合，同时把螺丝孔打偏 0.5 毫米。下面的例子检查导出的文件能否满足图纸中声明的尺寸和孔位要求。检查可以全程在本地完成，无须上传模型，也不需要 Blender 或模型 API。

**[安装自动修复](https://liamding.cc/mesh-repair-mcp/auto/?lang=zh)** · [下载示例零件和图纸要求](https://liamding.cc/mesh-repair-mcp/auto/sample-parts.zip) · [查看修复通过报告](https://liamding.cc/mesh-repair-mcp/auto/bracket-zh.html) · [查看孔距超差报告](https://liamding.cc/mesh-repair-mcp/auto/offset-zh.html)

想直接看助手发现孔距错误、修正参数、重新导出和复验，可在有 uv 的终端运行以下命令。请用全新的输出目录。

```sh
uvx --from mesh-repair-mcp==0.13.0 mesh-repair plate-loop --requirements '60×40×6 毫米安装板，两个直径 5 毫米的通孔，孔心 (-20,0) 和 (20,0) 毫米，孔距 40 毫米，公差 ±0.05 毫米。' --right-x 20.5 --lang zh --out trial
```

第一次故意把右孔放到 X = 20.5 毫米，孔距 40.50 毫米被拦截。第二次把右孔改回 X = 20 毫米，复验孔距 40.00 毫米。两次的 STL、参数和报告都保存在 `trial`，可通过 `trace.json` 对照。这个自动纠错示例限定为矩形双通孔板。其他模型可先看[如何固定图纸要求和复验](intent.md)。

解压示例包，打开项目并在新对话里说「按 drawing.json 的要求修复 bracket.stl，保留原件，给我中文验收报告和复验通过的副本。」如果助手无法读取图纸要求，可将 JSON 内容贴到对话中。

### 用自己的模型修复和复验

把 `part.stl` 换成自己的 STL、纯三角面 OBJ 或几何 NPZ 文件，在装有 uv 的终端运行 `uvx --from mesh-repair-mcp==0.13.0 mesh-repair auto part.stl --lang zh`。若手头有同一实体、同一坐标系下的核准原件，可以先比较，再决定是否按原件补回缺面。

```sh
uvx --from mesh-repair-mcp==0.13.0 mesh-repair auto damaged.stl --reference approved.stl --inspect-only --lang zh
uvx --from mesh-repair-mcp==0.13.0 mesh-repair auto damaged.stl --reference approved.stl --restore-missing --lang zh
```

从 0.12.1 起，`check` 和 `auto` 都要求提供独立的参考文件。同一文件及其硬链接会被拒绝。指定参考件但未指定偏差容限时，默认要求表面距离与法线角度偏差均为零。如果仅指定其中一项，就只校验该项偏差。STL 修复时，二进制单精度无法无损保存坐标的模型会改用 ASCII 输出。可查看 `stl_readback` 中的编码和最大顶点位移。

第二条命令只接受原有顶点位置和保留面与参考件完全对应的情况。参考件须独立通过实体验收。修复后和导出回读时都会对比完整的有向三角面，并复验图纸要求。没有参考件时，工具不会猜测哪些孔可以封。MCP 调用 `mesh_auto_repair` 时传入 `reference_path`，仅在明确要求补面时加 `restore_missing=true`。可查看[套筒的 96 个补面和保留的通孔](https://liamding.cc/mesh-repair-mcp/auto/collar-zh.html)，或[用 Blender 独立复验](blender-user-asset.md)。

自动修复默认只做网格清理和面朝向修正。未提供图纸要求时只检查几何。原件已经合格或复验未通过时，不会另存模型。两种模式均使用 [PyPI 0.13.0](https://pypi.org/project/mesh-repair-mcp/0.13.0/)。Codex 和 Claude Code 用户可选[插件](plugins.md)。`mesh-repair-auto` 用于自动修复并生成报告，`mesh-repair-mcp` 提供下文的四个 CAD 工具。同一客户端只需选择一种接入方式。

已安装 [uv](https://docs.astral.sh/uv/getting-started/installation/) 的用户也可以在示例包解压目录直接运行以下命令。

```sh
uvx --from mesh-repair-mcp==0.13.0 mesh-repair auto bracket.stl --contract drawing.json --lang zh
```

打开 `bracket-review/report.html` 对照修复前后的模型，查看复验结果。同一目录还有 `report.json` 和复验通过的 `repaired.stl`。要在项目中启用或移除自动修复，请参阅[安装与卸载指南](auto.md#set-up-or-remove-a-project-server)。

**[旋转查看 32 组实测模型](https://liamding.cc/mesh-repair-mcp/gallery/)** · [下载离线图库、模型和复现脚本](https://liamding.cc/mesh-repair-mcp/gallery/mesh-repair-gallery.zip) · [查看全部 48 个工具图解](../README.md#mcp-tools)

**[在线对比四个样件](https://liamding.cc/mesh-repair-mcp/?lang=zh)** · **[在 Google Colab 运行检查](https://colab.research.google.com/github/alphadl/mesh-repair-mcp/blob/main/examples/plate_demo/quickstart.ipynb)** · [Hugging Face 演示](https://huggingface.co/spaces/alphadl/mesh-repair-mcp) · [STL 数据集](https://huggingface.co/datasets/alphadl/mesh-repair-plates)

**接入四工具 CAD 模式** · [Codex](https://liamding.cc/mesh-repair-mcp/install/?lang=zh#codex) · [Claude Code](https://liamding.cc/mesh-repair-mcp/install/?lang=zh#claude-code) · [Claude Desktop](https://liamding.cc/mesh-repair-mcp/install/?lang=zh#claude-desktop) · [Cursor](https://liamding.cc/mesh-repair-mcp/install/?lang=zh#cursor) · [VS Code](https://liamding.cc/mesh-repair-mcp/install/?lang=zh#vscode)

**发行与收录** · [PyPI](https://pypi.org/project/mesh-repair-mcp/) · [GitHub Releases](https://github.com/alphadl/mesh-repair-mcp/releases/latest) · [MCP 官方目录](https://registry.modelcontextprotocol.io/?q=mesh-repair-mcp) · [Glama](https://glama.ai/mcp/servers/alphadl/mesh-repair-mcp) · [MCPservers.org](https://mcpservers.org/servers/alphadl/mesh-repair-mcp) · [TensorBlock MCP Index](https://www.tensorblock.co/mcp/servers/github-alphadl-mesh-repair-mcp-e6e7f68f)

## 一条命令试用

网页和 Hugging Face 演示展示预先计算的结果。切换“右移 0.5 mm”和“符合图纸”即可对比孔距和验收结论。也可以[下载离线包](https://liamding.cc/mesh-repair-mcp/two-hole-plate-demo.zip)，解压后打开 `open-me.html`。

如果想直接运行检查器，打开上方的 Google Colab，选择「运行时 → 全部运行」。它会在云端生成并检查四个样件，无需上传自己的模型。

已安装 [uv](https://docs.astral.sh/uv/) 时，在终端执行以下命令。每次运行请使用新的输出目录。

```sh
uvx --from mesh-repair-mcp==0.13.0 mesh-repair cad-demo --out plate-demo
```

演示会生成四份 STL、图纸要求 `plate.json` 和验收结果 `report.json`。图纸要求安装板外形为 60 × 40 × 6 mm，两个直径 5 mm 的通孔相距 40 mm。

| 文件 | 预期结果 | 原因 |
| --- | --- | --- |
| nominal.stl | ready | 满足声明的检查项 |
| missing.stl | failed | 缺少一个通孔 |
| offset.stl | failed | 右孔偏移 0.5 mm |
| undersized.stl | failed | 右孔直径只有 4 mm |

演示显示 4/4 表示四次判断都符合预期。若要切换中英文、对照图纸并下载模型，可[生成离线演示页](../examples/plate_demo/README.md)。

## 检查自己的零件

检查器支持直通孔侧壁含多层顶点的平板，包括 [SolidCraft 的默认 STL 导出](../examples/solidcraft/README.md)。外轮廓仍须一致。上下孔口的采样数或角度不同时，两端独立拟合必须识别出完全相同的孔壁三角面，并满足同一图纸目标。所有孔壁顶点的径向偏差不得超过拟合半径的百万分之一，每个面的法线与朝内径向的夹角不得超过 10°。此时仅验收名义尺寸，不能证明圆销可穿过。

两端孔距分别记录在 `lower_spacing` 和 `upper_spacing`。指定目标孔距时，`measured_spacing` 显示偏离目标较大的一端。孔心和孔径也按两端较大误差验收。独立拟合两端时，`cad_corrections` 对每项修改标明决定该项判定的端面 `rim` 和其实测值。盲孔、台阶孔、斜孔、倒角或采样不足仍可能需要复核。自相交检查独立执行。见 [Fine STL 复验案例](../examples/solidcraft/fine.md)。

在 Python 3.10 或更新版本的虚拟环境中安装后执行以下命令。

```sh
python -m pip install mesh-repair-mcp==0.13.0
mesh-repair doctor
mesh-repair check part.stl --json
mesh-repair check plate-demo/nominal.stl --contract plate-demo/plate.json --json
```

检查其他零件时，先根据自己的图纸填写[约束文件](../examples/cad/plate.json)。STL 不记录单位。尺寸、位置和公差要采用导出时的坐标系和单位。没有图纸约束时，工具主要检查闭合性、拓扑和自相交，无法判断孔位是否符合设计。

- `ready` 的退出码为 0，表示声明的几何检查通过。
- `failed` 的退出码为 1，查看 `failed_checks`。孔位或孔径错误应回到 CAD 参数修改。
- `error` 的退出码为 2，检查路径、依赖或约束格式。
- `needs_review` 的退出码为 3，查看 `unknown_checks` 和 `review_reasons`，暂缓自动交付。

**测量范围**仅包括单个平板上沿 Z 轴贯通的直圆孔。孔径来自轮廓顶点拟合。需要校验圆销时可以指定销直径和最小径向间隙。盲孔、斜孔、倒角或采样不足可能需要复核。这些检查不能替代完整装配验证、材料分析或打印工艺评估。

## 接入建模助手

[打开中文安装页](https://liamding.cc/mesh-repair-mcp/install/?lang=zh)，选择一个客户端和一种安装方式。Codex 可以预填安装请求，核对后再发送。Claude Code 可复制命令，在当前 CAD 项目里运行。Cursor 和 VS Code 可直接打开客户端确认安装。Claude Desktop 可下载 [扩展包](https://liamding.cc/mesh-repair-mcp/install/mesh-repair-mcp.mcpb)，在扩展管理的高级设置中安装并选择 CAD 导出文件夹。

希望助手能按图纸验收、区分建模错误和网格缺陷时，可改用 [Codex 或 Claude Code 插件](plugins.md)。同一客户端只需选择一种方式。跨项目使用时，请始终传入绝对路径。

### 只为一个项目安装

在 CAD 项目目录里执行以下命令，可将 `codex` 替换为 `claude`、`cursor` 或 `vscode`。

```sh
uvx --from mesh-repair-mcp==0.13.0 mesh-repair setup codex --mode cad --launcher uvx --dry-run
uvx --from mesh-repair-mcp==0.13.0 mesh-repair setup codex --mode cad --launcher uvx
```

第一条只预览。第二条会在临时目录启动服务，核对四个工具，再用 `mesh_check` 确认孔距为 40.00 mm 的样件通过、40.50 mm 的样件未通过。自检成功后才写入项目配置。配置包含本机路径，请勿提交到共享仓库。Codex 需先信任项目，Claude Code 首次打开需批准项目服务器。

如需单独自检，运行 `uvx --from mesh-repair-mcp==0.13.0 mesh-repair doctor --mcp --mode cad --launcher uvx`。遇到同名冲突或含注释的 JSON 时，安装器会停止写入。可在客户端移除旧配置后重试，也可按下方方式手动合并。

卸载时请在同一环境和项目中执行以下命令。会话和模型文件都会保留。

```sh
uvx --from mesh-repair-mcp==0.13.0 mesh-repair uninstall codex --mode cad --launcher uvx
```

### 手动生成配置

在 CAD 项目目录下执行以下命令。

```sh
mesh-repair mcp-config --cad --client codex --workspace mesh-work
```

将 `codex` 换成 `claude`、`cursor` 或 `vscode` 可生成对应配置。把输出合并到客户端已有设置，重新连接。服务器应能访问导出文件。

生成的 CAD 配置会把当前目录记作项目根目录。可用 `--project-dir` 指定其他目录。`--workspace` 是保存会话的可写目录。它不会改变模型路径的解析方式。若通过 uvx 启动，可显式加上 `--launcher uvx` 生成固定版本的启动命令。若服务器未绑定项目目录，请传入服务器可见的绝对路径。

> 在当前项目中找到 plate-demo/plate.json 和 plate-demo/offset.stl，确认两者的绝对路径。读取 JSON 对象作为 acceptance，调用 mesh_check 检查该 STL 的绝对路径。告诉我孔距差了多少，哪个参数需要修改。保留原始文件。

`mesh_fix` 在分支上尝试清理网格和统一朝向。用 `mesh_compare` 对照原件，再用 `mesh_deliver` 将已经通过验收的版本导出到新路径。STL 会在发布前重读并再次验收。

[完整参数与 CI 示例](cad.md) · [build123d 和 OpenSCAD 接入](../examples/integrations/README.md) · [报告使用体验](https://github.com/alphadl/mesh-repair-mcp/issues/new/choose)
