# Mesh Repair Core for GitHub Copilot CLI

Check a local STL against a drawing and review a repair before exporting a
copy. The plugin provides the `verify-mesh` skill and the five Core MCP tools.

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) so
`uvx` is on your PATH. From a checkout of this repository, load the plugin
for one session with a recent GitHub Copilot CLI.

```sh
copilot --plugin-dir ./plugins/mesh-repair-core
```

Check `/mcp` for `mesh-repair-core`. Replace the sample filename and
measurements with those from your project.

> Use verify-mesh to check plate.stl. Units are mm. The drawing calls for
> two 5 mm through holes centered at (-20, 0) and (20, 0). Allow 0.05 mm
> for each center and diameter. Check center spacing separately against
> 40 ± 0.05 mm. Report only.

A spacing of 40.08 mm fails even on a closed mesh. Correct the spacing in
CAD and recheck the new export. For mesh cleanup, ask to compare a repair
with the original and approve a new output path before delivery.

The first launch downloads the pinned server and dependencies via `uvx`.
The server runs locally over stdio, uses `~/.mesh-repair-workspace` for
sessions and returns paths and measurements to Copilot. Inspection with
`mesh_check` leaves the input alone. Saving a report or exporting a copy
writes new files. Review tool permissions before approving these actions.
