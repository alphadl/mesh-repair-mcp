# Agentic Mesh Workbench

Give a Blender or MCP agent a way to **try a mesh edit, inspect the result, and undo it**. Every proposal refers to a specific revision. A second agent can reopen the same workspace and see exactly which geometry was accepted.

## Try it

From the checkout, with Python 3.10 or newer:

```sh
python -m venv .venv
source .venv/bin/activate
python -m pip install .
agentic-mesh demo --out-dir first-repair
```

The terminal prints a short summary. Add `--json` for the entire report. Open `first-repair/report.json` for the diagnosis and decisions, or open `first-repair/candidate.obj` in your mesh viewer. To hand the same session to an agent:

```sh
agentic-mesh mcp-config --workspace first-repair/workspace
```

Paste the printed server entry into your MCP client. Ask it: **“Inspect session `<session_id from the report>`. What changed, and which checks are still open?”** The demo and portable tools run locally without a model key. To enable the Blender tools, add `--blender /absolute/path/to/blender` when generating the configuration.

## Three cases you can reproduce

### 1. Fix an inside-out part with a duplicate triangle

An exported tetrahedron contains five triangle rows, one of them duplicated, and an unused vertex. The repeated face makes three edges appear non-manifold. First the planner removes the duplicate and compacts the indices. It can then identify the closed shell and turn it outward.

![Projection of the demo mesh before and after repair](docs/images/first-repair.svg)

| Measured property | Input | Reopened candidate |
| --- | ---: | ---: |
| Vertices / triangles | 5 / 5 | 4 / 4 |
| Duplicate faces / unused vertices | 1 / 1 | 0 / 0 |
| Non-manifold edges | 3 | 0 |
| Closed shells | 0 | 1 |

Two accepted edits produced the exported file. Its geometry digest matches the selected revision. The result says `needs_review` because self-intersection remains unverified. Try the [input OBJ](examples/meshes/inverted-tetrahedron.obj) with `agentic-mesh run examples/meshes/inverted-tetrahedron.obj --out-dir my-part --save-candidate`.

### 2. Keep an inner cavity intact

Two nested tetrahedral shells model an outer wall and the inner boundary of a cavity. Automatically orienting both shells outward could change the meaning of the inner wall. The bounds overlap, so `orient` refuses to choose a solid interpretation. All **8 triangles** survive, the geometry digest stays identical, and the session stays at **revision 0**. An agent can show the refusal to its user before trying a different modeling operation. The bounds test is conservative and can also flag separated surfaces with overlapping bounds.

### 3. Repair winding on a Blender object with a UV layout

A generated Blender part has one inward shell, two assigned materials and a named UV layer. The agent snapshots the object, proposes `orient` and accepts the edit. On explicit review export the adapter checks per-corner UV correspondence and per-face material assignments, then writes a separate scene containing both the original and the repaired object.

In Blender **4.3.2**, reopening the new scene found **1 → 0 inward shells**, UV layer `Print layout`, and both `Base coat` and `Marking`. The original object's geometry digest and the source file’s SHA-256 were unchanged. A changed source file causes writeback to refuse the stale snapshot.

Reproduce the first two cases with the first command below. The second runs all three with your installed Blender. Use a fresh output directory for each run.

```sh
python examples/cases.py case-results
AGENTIC_MESH_BLENDER=/path/to/blender python examples/cases.py case-results-blender --blender
```

[Case generator](examples/cases.py) · [Measured JSON](docs/cases.json) · [Blender fixture](examples/blender_fixture.py). These are synthetic regression cases; real-asset repair rates and model-specific planning quality have not been measured.

## Interfaces and scope

| Need | Entry point |
| --- | --- |
| Local geometry file | `agentic-mesh run INPUT --out-dir NEW_DIR`; add `--save-candidate` for a review OBJ |
| Browse all tool schemas | `agentic-mesh tools` or [tool reference](docs/tools.md) |
| Python session or agent integration | [Python API](docs/api.md) |
| Architecture and persistent storage | [Design](docs/architecture.md) |
| Continue a legacy deployment | [Migration and compatibility](docs/migration.md) |
| Verify a build | [Release checks](docs/release.md) |

The portable kernel implements three edits: compact unused vertices, clean degenerate or duplicate indexed faces, and orient manifold patches. The workbench accepts plain triangle OBJ, STL, geometry NPZ and mesh JSON. STL has no index table; import shares exact positions. Use Blender for object-aware scenes. An explicit geometry-only copy can drop attributes. Use the workspace and these local file tools with trusted assets and clients.

MIT licensed. [License](LICENSE) · [Project lineage](PROVENANCE.md).
