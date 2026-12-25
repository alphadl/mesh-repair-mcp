# Mesh Repair MCP

**A verification and repair layer for AI-generated 3D geometry.**

[See a mesh repair](./cases/) that closes a gap while preserving the bore, or compare four watertight STL exports against one drawing below.

[Open the demo](./index.html) · [15-second walkthrough](./mesh-repair-cad.mp4) · [Offline archive](./two-hole-plate-demo.zip) · [Source](https://github.com/alphadl/mesh-repair-mcp/tree/24291715f73277e97b051f8f320c731aeb09abd6/examples/plate_demo)

This branch hosts static assets only. The four synthetic STL files and the measured verdicts come from revision `24291715f73277e97b051f8f320c731aeb09abd6`. All geometry is embedded. To use the offline archive, extract it and open `open-me.html` in a browser. For your own files, run [the local checker](https://github.com/alphadl/mesh-repair-mcp/blob/v0.7.1/docs/cad.md).

## CAD workflows in 0.6.0

[SolidCraft replay](./solidcraft/) · [Desktop launcher](./solidcraft/mesh-repair-view-setup.zip) · [Workshop panel](https://workshop.solidcraft.io/plugin/alphadl/mesh-check-viewer) · [Download designs, exports and checks](./solidcraft/plate-replay.zip)

Mesh Repair MCP 0.6.0 checked both the default and compact exports of a two-hole plate from SolidCraft 0.68.0. Each pair measures 40.08 mm before correction and 40.00 mm after. The [default run](./solidcraft/trace.json) and [compact run](./solidcraft/compact/trace.json) list the exact STL hashes. The video shows the original compact run with 0.5.0.

- [FreeCAD](https://github.com/alphadl/mesh-repair-mcp/tree/main/examples/freecad/) checks an export from a single selected solid and keeps the report next to the STL.
- [CadQuery](https://github.com/alphadl/mesh-repair-mcp/tree/main/examples/cadquery/) checks hole spacing in exports with identical part volumes and bounding boxes.
- [build123d](https://github.com/alphadl/mesh-repair-mcp/tree/main/examples/build123d/) checks how tessellation changes the minimum clearance for a straight pin.

## Auto repair · 0.7.1

[Choose a client](./auto/) · [中文](./auto/?lang=zh) · [Try the sample models](./auto/sample-parts.zip)

The launchers, editor links and Claude Desktop bundle use [Mesh Repair MCP 0.7.1](https://pypi.org/project/mesh-repair-mcp/0.7.1/). To rebuild, install the [release](https://github.com/alphadl/mesh-repair-mcp/releases/tag/v0.7.1) and run `python scripts/build_auto_page.py NEW_FOLDER` from its source checkout.

## Client setup

[Choose a client](./install/) · [中文](./install/?lang=zh)

The setup page and Claude Desktop extension use the released 0.7.1 server.
Refresh the page from `docs/install/index.html` and run
`python scripts/build_mcpb.py --out PATH_TO_PAGES/install/mesh-repair-mcp.mcpb`
from the source checkout. Verify the links and regenerate `SHA256SUMS` before publishing.

## 3D mesh comparisons

[Explore 32 models side by side](./gallery/) · [Offline gallery, models and recipes](./gallery/mesh-repair-gallery.zip) · [Rebuild from source](https://github.com/alphadl/mesh-repair-mcp/tree/9752cae9d67f883eaafc85e0e2b4bf992e77e93f/examples/visual_gallery)

Extract the ZIP and open `index.html`. The viewer runs locally. Each pair has a separate input and output OBJ and a recipe. The two native-only fixtures contain inputs and parameters only.

## CAD verification and browser tools

[Try an STL locally](./playground/) · [Compare six exports](./integrations/) · [Review all 30 synthetic cases](./benchmark/)

The browser inspects STL topology. For drawing checks, freeze a [plate plan](https://github.com/alphadl/mesh-repair-mcp/blob/v0.7.1/docs/intent.md) and recheck the actual saved export.
