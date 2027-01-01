# Which file passed?

Keep the report next to the files from that run. Choose a new directory when you repeat a check. If you need to check a file that may have changed, run the checker again. A card imported from a report summarizes a past run and never opens the paths in that report.

## A two-command example

With the package installed, run these in a fresh folder.

```sh
mesh-repair glb-demo --out demo
mesh-repair auto demo/seam.glb --geometry-copy --out-dir pair
```

Read `pair/report.json`. The original has four boundary edges by index. Matching the seam closes the geometry copy without moving vertices. The input keeps its own verdict. Open `pair/report.html` to see both.

| Auto field | Example | Meaning |
| --- | --- | --- |
| `delivery_status` on a pair request | `needs_review` | Original indexed geometry |
| `geometry_copy.status` | `ready` | Closed geometry only |
| `status` | `ready` | Overall Auto decision, including checks on the render copy |
| `export_verified` | `true` | Auto verified an export during this run |
| `output_path` / `render_path` | `geometry.glb` / `render.glb` | Surface for geometry checks / model for checking appearance |

A wrong image declaration can block an Auto pair even when the geometry passes. A repair that clears all intersections can still exceed the shape limits. Never pass a review file to the next job as an approved export.

## Automating Auto

For **a newly exported GLB pair** in Auto, check all four fields. Use the same check with the CLI JSON, Python return value and `mesh_auto_repair` structured result. Handle input errors before reading a report.

```python
import json
from pathlib import Path

result = json.loads(Path("pair/report.json").read_bytes())
if (result.get("status") == "ready" and result.get("export_verified") is True
        and result.get("output_path") and result.get("render_path")):
    print(result["output_path"], result["render_path"])
else:
    print("No verified pair. Review the report.")
```

For a single output, require the first three checks. A clean original can be ready without a new file. Auto exit codes are 0 (ready), 1 (failed), 2 (error, possibly no report) and 3 (needs review). A successful MCP call can carry a blocked verdict.

For a **standalone** `mesh-repair glb` or `mesh_glb_audit` request, choose the target in the [GLB guide](glb.md). A strict check uses `delivery_status`. A geometry copy uses `geometry_copy.status` for the geometry. A render-only correction cannot establish geometry readiness. The top-level index check alone cannot approve a mesh.

## Upgrading an integration

- Pin the Python package or the CLI version you test. For a GitHub Action, pin the reviewed commit. Refresh a separately installed [agent skill](share.md) when its runner changes.
- For patch releases, preserve Auto's public flags, exit codes, documented JSON keys and their meaning, and the public MCP arguments. Ignore additional report fields. Treat missing evidence and unknown statuses as unverified.
- Fixes can change individual decisions. Describe those changes in the [changelog](../CHANGELOG.md), including an example and any necessary migration. Reserve incompatible interface changes for a minor or major release with migration instructions.
- Group routine changes into stable releases roughly every two weeks. Test experimental behavior on development branches or explicit previews. Ship important fixes sooner. The [release checks](release.md) cover CLI, JSON, HTML and share-card agreement on three synthetic GLBs. CI also tests the MCP handoff. The sample exercises file handling and geometry. It does not establish printability.

## If a decision looks wrong

Expand **Optional diagnostic summary** in the offline report. Select only the values you can share, then [open the public issue form](https://github.com/alphadl/mesh-repair-mcp/issues/new?template=mesh-report.yml). The form opens without your results. Provide a tiny synthetic example when possible and keep the original file, drawing, paths and full reports local.
