# Mesh Repair MCP · Interactive CAD example

[Open the demo](./index.html) · [15-second walkthrough](./mesh-repair-cad.mp4) · [Offline archive](./two-hole-plate-demo.zip) · [Source](https://github.com/alphadl/mesh-repair-mcp/tree/24291715f73277e97b051f8f320c731aeb09abd6/examples/plate_demo)

This branch hosts static assets only. The four synthetic STL files and the measured verdicts come from revision `24291715f73277e97b051f8f320c731aeb09abd6`. All geometry is embedded. To use the offline archive, extract it and open `open-me.html` in a browser. For your own files, run [the local checker](https://github.com/alphadl/mesh-repair-mcp/blob/24291715f73277e97b051f8f320c731aeb09abd6/docs/cad.md).

## Client setup

[Choose a client](./install/) · [中文](./install/?lang=zh)

The setup page and Claude Desktop extension use the released 0.3.1 server.
Refresh the page from `docs/install/index.html` and run
`python scripts/build_mcpb.py --out PATH_TO_PAGES/install/mesh-repair-mcp.mcpb`
from the source checkout. Verify the links and regenerate `SHA256SUMS` before publishing.
