# Contributing to Mesh Repair MCP

[First issues](https://github.com/alphadl/mesh-repair-mcp/contribute) · [All tasks looking for help](https://github.com/alphadl/mesh-repair-mcp/issues?q=is%3Aissue+is%3Aopen+label%3A%22help+wanted%22) · [Report a mesh result](https://github.com/alphadl/mesh-repair-mcp/issues/new?template=mesh-report.yml)

A tiny model that exposes a wrong decision is a useful contribution on its own. You can also improve a workflow, add a test or fix a bug. English and Chinese are both welcome.

欢迎用中文或英文参与。可以从一个能复现误判的小模型、一条测试或一处文档改进入手。无需分享原始模型。

## Reproduce a repair problem

Choose the closest form. A short description is enough to start.

| What happened | Where to start |
| --- | --- |
| A model passed unexpectedly, got stuck or changed shape | [Report a mesh result · 反馈网格结果](https://github.com/alphadl/mesh-repair-mcp/issues/new?template=mesh-report.yml) |
| An exported part disagrees with a drawing | [Report a CAD check · 反馈尺寸验收](https://github.com/alphadl/mesh-repair-mcp/issues/new?template=cad-regression.yml) |
| A task has no matching tool | [Request a tool · 建议新增工具](https://github.com/alphadl/mesh-repair-mcp/issues/new?template=missing-tool.yml) |

**Issues are public.** Describe the smallest synthetic case you can. Include the command or MCP arguments, the expected and observed outcomes, and the package and client versions if known. Replace local paths with placeholders. Keep customer data, meshes, textures, credentials, full reports and project files private. Review even numerical summaries before posting.

## Share a workflow · 分享使用案例

[Browse examples](https://liamding.cc/mesh-repair-mcp/cases/) · [查看中文案例](https://liamding.cc/mesh-repair-mcp/cases/?lang=zh) · [Share a workflow / 分享使用案例](https://github.com/alphadl/mesh-repair-mcp/issues/new?template=integration.yml)

Tell us which app you used, what worked or where setup stopped. 请简述使用的应用、结果或卡住的步骤。公开反馈前请检查并删除敏感信息。

## Try a first contribution

1. Choose an open task above. Check for an existing pull request and leave a short comment about the part you want to tackle so others can coordinate.
2. Fork the repository and create a branch from the current `main`. Keep the change focused on one behavior.
3. Run the smallest relevant test locally. Open a draft pull request if you want feedback on a reproduction before attempting a fix.

### A small case that changed the checker

In [issue #20](https://github.com/alphadl/mesh-repair-mcp/issues/20), two closed cubes touch at one corner. Every edge has two incident faces. Grouping the two coincident corners creates a non-manifold vertex. See [the fixture and assertions](tests/test_glb.py) in `corner_cubes` and `test_corner_touching_cubes`. A neighboring case can change just the relative position of the cubes.

From the repository root, activate a Python 3.10+ virtual environment. This single test needs only the base package and runs locally without Blender, a model download or an API key.

```sh
python -m pip install -e .
python -m unittest discover -s tests -p test_glb.py -k corner_touching_cubes -v
```

Expect one passing test. The indexed and exact-position views both have zero boundary edges. The non-manifold vertex count changes from zero to one and the source stays unchanged.

## Run the tests

To check broader changes, install the exchange-file support and run both suites.

```sh
python -m pip install -e '.[assets]'
python -m unittest discover -s tests -v
python -m unittest discover -s tests/advanced -v
```

The first suite covers the preview workflow, CLI and MCP entry points. The second covers advanced operations, sessions and backends. See the [dependency guide](docs/dependencies.md) for optional extras. Tests that import Blender's `bpy` module run inside Blender. The [release checks](docs/release.md) describe the Blender commands and wheel checks used in CI.

## Submit a change

Link the issue and describe what changed, how to reproduce it and which tests you ran. Mention any checks skipped because a dependency was unavailable. For documentation changes, try the commands in a new directory.

For a repair change, include a small synthetic fixture, an assertion about what must survive and a case that must still be withheld. Examples include a design opening that must stay open or UVs that must survive a cleanup. Distinguish the input verdict from the saved copy's verdict. Avoid relaxing tolerances to make a fixture pass.

For public tool changes, update the [argument reference](docs/tools.md) and [worked example](docs/tool-examples.md). The [architecture guide](docs/architecture.md) maps the CLI, workspaces and backends to their source files.
