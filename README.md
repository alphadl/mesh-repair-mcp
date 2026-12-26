# Mesh Repair MCP

**A verification and repair layer for AI-generated 3D geometry.**

[See a mesh repair](./cases/) that closes a gap while preserving the bore, or compare four watertight STL exports against one drawing below.

[Open the demo](./index.html) · [15-second walkthrough](./mesh-repair-cad.mp4) · [Offline archive](./two-hole-plate-demo.zip) · [Source](https://github.com/alphadl/mesh-repair-mcp/tree/24291715f73277e97b051f8f320c731aeb09abd6/examples/plate_demo)

This branch hosts static assets only. The four synthetic STL files and the measured verdicts come from revision `24291715f73277e97b051f8f320c731aeb09abd6`. All geometry is embedded. To use the offline archive, extract it and open `open-me.html` in a browser. For your own files, run [the local checker](https://github.com/alphadl/mesh-repair-mcp/blob/v0.8.1/docs/cad.md).

## Paired cleanup of whole GLBs

[Whole-file comparison](./verification/#whole-agents) · [中文](./verification/?lang=zh#whole-agents) · [All 41 pairs](./verification/whole-agents.json)

Across 82 fresh Codex contexts, Python passed 33/33 targeted index repairs and Python with optional Full MCP passed 33/33. The connected agents made no MCP tool calls and solved the tasks in Python. A separate direct tool run produced 8/33 verified review copies. The task covered index cleanup only.

## When agents used the repair tools

[Full and Auto results](./verification/#adoption) · [中文](./verification/?lang=zh#adoption) · [Task records](./verification/repair-adoption.json)

In a Full client that displayed the server's startup guide, verified STL deliveries matching the tool output rose from 0/3 to 3/3. Both arms made 12/12 correct decisions. The same three STL tasks also appear in two other comparisons. The new guide is on main. Installer links still use 0.8.1.

## Paired agent trial · 0.8.1

[Python vs Python + Full MCP](./verification/#paired) · [中文](./verification/?lang=zh#paired) · [Task scores and tool traces](./verification/paired-0.8.1.json)

Both arms scored 12/12 across 24 fresh Codex contexts. The MCP arm submitted fewer Python characters and ran more snippets. The comparison covers one set of small, matched inputs. It provides no token or cost estimate.

## Strict GLB checks in 0.8.1

[Explore 100 complete GLBs and 12 delivery tasks](./verification/) · [中文](./verification/?lang=zh) · [Study data](./verification/study.json) · [Sample report](./verification/sample-en.html) · [中文报告](./verification/sample-zh.html)

Try [the textured GLB](./verification/textured.glb) or run `mesh-repair glb asset.glb --strict --out-dir audit` with the installed package. Use a fresh output directory and open `audit/report.html`. Compare the original indices with vertices grouped by exact position before deciding whether to weld. The [GLB guide](https://github.com/alphadl/mesh-repair-mcp/blob/v0.8.1/docs/glb.md) explains the optional index cleanup and readback checks.

The 0.8.0 study records self-intersection searches separately from the GLB command. Its public repair targets appeared in other inputs, so the agent results are regression evidence only. The 12 controlled tasks score the agents’ saved files and decisions to withhold delivery. The [original audit](./generated/) includes a separate repair comparison on 256-triangle patches.

## CAD workflows in 0.6.0

[SolidCraft replay](./solidcraft/) · [Desktop launcher](./solidcraft/mesh-repair-view-setup.zip) · [Workshop panel](https://workshop.solidcraft.io/plugin/alphadl/mesh-check-viewer) · [Download designs, exports and checks](./solidcraft/plate-replay.zip)

Mesh Repair MCP 0.6.0 checked both the default and compact exports of a two-hole plate from SolidCraft 0.68.0. Each pair measures 40.08 mm before correction and 40.00 mm after. The [default run](./solidcraft/trace.json) and [compact run](./solidcraft/compact/trace.json) list the exact STL hashes. The video shows the original compact run with 0.5.0.

- [FreeCAD](https://github.com/alphadl/mesh-repair-mcp/tree/main/examples/freecad/) checks an export from a single selected solid and keeps the report next to the STL.
- [CadQuery](https://github.com/alphadl/mesh-repair-mcp/tree/main/examples/cadquery/) checks hole spacing in exports with identical part volumes and bounding boxes.
- [build123d](https://github.com/alphadl/mesh-repair-mcp/tree/main/examples/build123d/) checks how tessellation changes the minimum clearance for a straight pin.

## Auto repair · 0.8.1

[Choose a client](./auto/) · [中文](./auto/?lang=zh) · [Try the sample models](./auto/sample-parts.zip)

The launchers, editor links and Claude Desktop bundle use [Mesh Repair MCP 0.8.1](https://pypi.org/project/mesh-repair-mcp/0.8.1/). To rebuild, install the [release](https://github.com/alphadl/mesh-repair-mcp/releases/tag/v0.8.1) and run `python scripts/build_auto_page.py NEW_FOLDER` from its source checkout.

## Client setup

[Choose a client](./install/) · [中文](./install/?lang=zh)

The setup page and Claude Desktop extension use the released 0.8.1 server.
Refresh the page from `docs/install/index.html` and run
`python scripts/build_mcpb.py --out PATH_TO_PAGES/install/mesh-repair-mcp.mcpb`
from the source checkout. Verify the links and regenerate `SHA256SUMS` before publishing.

## 3D mesh comparisons

[Explore 32 models side by side](./gallery/) · [Offline gallery, models and recipes](./gallery/mesh-repair-gallery.zip) · [Rebuild from source](https://github.com/alphadl/mesh-repair-mcp/tree/9752cae9d67f883eaafc85e0e2b4bf992e77e93f/examples/visual_gallery)

Extract the ZIP and open `index.html`. The viewer runs locally. Each pair has a separate input and output OBJ and a recipe. The two native-only fixtures contain inputs and parameters only.

## CAD verification and browser tools

[Try an STL locally](./playground/) · [Compare six exports](./integrations/) · [Review all 30 synthetic cases](./benchmark/)

The browser inspects STL topology. For drawing checks, freeze a [plate plan](https://github.com/alphadl/mesh-repair-mcp/blob/v0.8.1/docs/intent.md) and recheck the actual saved export.
