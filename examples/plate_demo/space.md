---
title: Mesh Repair MCP · The two-hole plate
emoji: 📐
colorFrom: blue
colorTo: green
sdk: static
app_file: index.html
license: mit
short_description: Check four STL plates against one CAD drawing.
---

# Can a watertight part still be wrong?

Choose any of four synthetic parts. Compare the actual mesh rim with the drawing,
inspect the recorded verdict and download the STL, drawing or check report.
All data is embedded in `index.html` so it works offline. No models are
uploaded or checked live.

The checks cover a straight extrusion along Z, with circular through-bores
approximated by polygons. A fitted diameter does not establish minimum
clearance or printability. [Source and reproduction instructions](https://github.com/alphadl/mesh-repair-mcp/tree/main/examples/plate_demo).
