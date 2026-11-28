# Contributing to Mesh Repair MCP

## Reproduce a repair problem

Open an [issue](https://github.com/alphadl/mesh-repair-mcp/issues) with the tool or command you ran, the result you expected and the result you got. Include the package version and backend. If Blender was involved, include its version too.

A small mesh or a script that constructs it makes a good regression case. For example, if a hole repair closes a design opening, mark which boundary should stay open. Strip private geometry, textures and local paths before sharing files.

## Run the tests

From the repository root, use a Python 3.10+ virtual environment. An editable install picks up changes in `src/` as you work. The `assets` extra enables exchange-file tests.

```sh
python -m pip install -e '.[assets]'
python -m unittest discover -s tests -v
python -m unittest discover -s tests/advanced -v
```

The first suite covers the preview workflow and the shared CLI and MCP entry points. The second covers advanced operations, sessions and backends. Tests that import Blender's `bpy` module run inside Blender. The [release checks](docs/release.md) give the Blender commands and wheel checks used in CI.

## Submit a change

For a repair change, include a small fixture and an assertion about the result, such as the boundary count or the material assignments that should survive. For a public tool change, update its [argument reference](docs/tools.md) and its [worked example](README.md#mcp-tools).

The [architecture guide](docs/architecture.md) maps the CLI, workspaces and backends to their source files. In the pull request, describe the observed change and which tests you ran.
