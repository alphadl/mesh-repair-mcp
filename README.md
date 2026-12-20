# Mesh Repair MCP · Interactive CAD example

[Open the demo](./index.html) · [15-second walkthrough](./mesh-repair-cad.mp4) · [Offline archive](./two-hole-plate-demo.zip) · [Source](https://github.com/alphadl/mesh-repair-mcp/tree/24291715f73277e97b051f8f320c731aeb09abd6/examples/plate_demo)

This branch hosts static assets only. The four synthetic STL files and the measured verdicts come from revision `24291715f73277e97b051f8f320c731aeb09abd6`. All geometry is embedded. To use the offline archive, extract it and open `open-me.html` in a browser. For your own files, run [the local checker](https://github.com/alphadl/mesh-repair-mcp/blob/24291715f73277e97b051f8f320c731aeb09abd6/docs/cad.md).

## Auto repair preview

[Choose a client](./auto/) · [中文](./auto/?lang=zh) · [Try the sample models](./auto/sample-parts.zip)

The project launchers, editor links and Claude Desktop bundle run the same pinned [server revision](https://github.com/alphadl/mesh-repair-mcp/commit/1b81f61777dd3f89bf52923e87e7193276f0b5ff). Rebuild the examples, installers and checksums with the [page builder](https://github.com/alphadl/mesh-repair-mcp/blob/60cb36d62ab290f73d888ce6f30c5f4376e7371c/scripts/build_auto_page.py) from the corresponding checkout.

## Client setup

[Choose a client](./install/) · [中文](./install/?lang=zh)

The setup page and Claude Desktop extension use the released 0.3.1 server.
Refresh the page from `docs/install/index.html` and run
`python scripts/build_mcpb.py --out PATH_TO_PAGES/install/mesh-repair-mcp.mcpb`
from the source checkout. Verify the links and regenerate `SHA256SUMS` before publishing.

## 3D mesh comparisons

[Explore 32 models side by side](./gallery/) · [Offline gallery, models and recipes](./gallery/mesh-repair-gallery.zip) · [Rebuild from source](https://github.com/alphadl/mesh-repair-mcp/tree/9752cae9d67f883eaafc85e0e2b4bf992e77e93f/examples/visual_gallery)

Extract the ZIP and open `index.html`. The viewer runs locally. Each pair has a separate input and output OBJ and a recipe. The two native-only fixtures contain inputs and parameters only.
