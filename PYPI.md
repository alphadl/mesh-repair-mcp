# Mesh Repair MCP

<!-- mcp-name: io.github.alphadl/mesh-repair-mcp -->

**Can your CAD agent catch a mounting hole that is 0.5 mm out of place?**
Check the STL on disk against the drawing, preview repairs on copies and
verify the exported mesh. The core checks run locally with Python 3.10+
and NumPy. They require no model upload, API key or Blender installation.

**[Set up Auto repair](https://liamding.cc/mesh-repair-mcp/auto/)** · [中文安装与验收](https://liamding.cc/mesh-repair-mcp/auto/?lang=zh) · [Verified export](https://liamding.cc/mesh-repair-mcp/auto/bracket-en.html) · [Blocked export](https://liamding.cc/mesh-repair-mcp/auto/offset-en.html)

[Download the two sample parts](https://liamding.cc/mesh-repair-mcp/auto/sample-parts.zip) and run this command in the unzipped folder with [uv](https://docs.astral.sh/uv/).

```sh
uvx --from mesh-repair-mcp==0.4.0 mesh-repair auto bracket.stl --contract drawing.json
```

Open `bracket-review/report.html` to compare the original and the verified export. The same folder contains `report.json` and `repaired.stl`. Try `offset.stl` to see a failed drawing check. Auto leaves the original intact and withholds the copy.

[Auto mode](https://github.com/alphadl/mesh-repair-mcp/blob/main/docs/auto.md) limits repairs to cleanup and face orientation. Without supplied requirements, the verdict covers geometry alone. Add `--lang zh` for a Chinese report.

**[Explore 32 model pairs in 3D](https://liamding.cc/mesh-repair-mcp/gallery/)** · [Download the offline gallery](https://liamding.cc/mesh-repair-mcp/gallery/mesh-repair-gallery.zip) · [Illustrated tool guide](https://github.com/alphadl/mesh-repair-mcp#mcp-tools)

**[Try the browser demo](https://liamding.cc/mesh-repair-mcp/)** · **[Run in Google Colab](https://colab.research.google.com/github/alphadl/mesh-repair-mcp/blob/main/examples/plate_demo/quickstart.ipynb)** · [Hugging Face Space](https://huggingface.co/spaces/alphadl/mesh-repair-mcp) · [STL dataset](https://huggingface.co/datasets/alphadl/mesh-repair-plates) · [中文演示](https://liamding.cc/mesh-repair-mcp/?lang=zh)

**Set up the four CAD tools** · [Codex](https://liamding.cc/mesh-repair-mcp/install/#codex) · [Claude Code](https://liamding.cc/mesh-repair-mcp/install/#claude-code) · [Claude Desktop](https://liamding.cc/mesh-repair-mcp/install/#claude-desktop) · [Cursor](https://liamding.cc/mesh-repair-mcp/install/#cursor) · [VS Code](https://liamding.cc/mesh-repair-mcp/install/#vscode) · [中文安装](https://liamding.cc/mesh-repair-mcp/install/?lang=zh)

[GitHub](https://github.com/alphadl/mesh-repair-mcp) · [Releases](https://github.com/alphadl/mesh-repair-mcp/releases/latest) · [Official MCP Registry](https://registry.modelcontextprotocol.io/?q=mesh-repair-mcp) · [Glama](https://glama.ai/mcp/servers/alphadl/mesh-repair-mcp) · [MCPservers.org](https://mcpservers.org/servers/alphadl/mesh-repair-mcp) · [TensorBlock MCP Index](https://www.tensorblock.co/mcp/servers/github-alphadl-mesh-repair-mcp-e6e7f68f) · [Offline demo and models](https://liamding.cc/mesh-repair-mcp/two-hole-plate-demo.zip)

![The measured hole spacing changes from 40.50 to 40.00 mm after correcting the CAD source and exporting again.](https://raw.githubusercontent.com/alphadl/mesh-repair-mcp/main/docs/images/cad-plate.gif)

## Check four parts against one drawing

Run in a fresh directory with [uv](https://docs.astral.sh/uv/).

```sh
uvx --from mesh-repair-mcp mesh-repair cad-demo --out plate-demo
```

All four plates are watertight. Only one matches the drawing. Open
`plate-demo/report.json` to see which plate lost a hole, which has
40.5 mm spacing instead of 40 mm and which has a 4 mm bore instead of 5 mm.

## Check your own STL

Install in a virtual environment. Replace `part.stl` with your file.

```sh
python -m pip install mesh-repair-mcp
mesh-repair doctor
mesh-repair check part.stl --json
```

For dimensional checks, adapt the [drawing requirements](https://github.com/alphadl/mesh-repair-mcp/blob/main/examples/cad/plate.json) and pass `--contract requirements.json`. Use the same coordinates and units as the export. STL files carry no unit information.

## Connect an MCP client

Run `mesh-repair setup codex` in your project for the two Auto tools, `mesh_check` and `mesh_auto_repair`. Substitute `claude`, `cursor` or `vscode` to configure another client. Choose one mode per client. For separate control over each CAD step, use the following configuration.

```sh
mesh-repair mcp-config --cad --client codex --workspace mesh-work
```

Run this from your CAD project directory. With uvx, add `--launcher uvx` for a version-pinned launch command. Regenerate older configurations and give the agent absolute paths to exported files.

Choose `codex`, `claude`, `cursor` or `vscode`. Add the generated settings to your client and reconnect. The focused server exposes `mesh_check`, `mesh_fix`, `mesh_compare` and `mesh_deliver`. Omit `--cad` for the full catalog.

Hole measurements cover straight circular through-bores along Z on a single flat plate. Correct misplaced holes in the CAD source and export again. A passing result covers the specified checks only. Assembly, materials and print settings require separate review.

[CAD guide](https://github.com/alphadl/mesh-repair-mcp/blob/main/docs/cad.md) · [中文指南](https://github.com/alphadl/mesh-repair-mcp/blob/main/docs/cad-zh.md) · [build123d and OpenSCAD](https://github.com/alphadl/mesh-repair-mcp/blob/main/examples/integrations/README.md) · [Report a problem](https://github.com/alphadl/mesh-repair-mcp/issues/new/choose)
