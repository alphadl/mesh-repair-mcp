# Python API

## Preview an edit

From the source checkout with the package installed, this example opens the README mesh and previews one cleanup. It leaves the session on disk so an MCP client using the same workspace can continue.

```python
from agentic_mesh import Workspace
from agentic_mesh.io import load_mesh

desk = Workspace("review-workspace")
sid = desk.open(load_mesh("examples/meshes/inverted-tetrahedron.obj"))
state = desk.inspect(sid)
proposal = desk.propose(sid, "clean", expected_version=state["version"])
print(proposal["preview"], proposal["reasons"])
if proposal["admissible"]:
    desk.accept(sid, proposal["candidate_id"])
else:
    desk.reject(sid, proposal["candidate_id"])
print(desk.inspect(sid)["review_reasons"])
```

`desk.surface(sid)` returns an immutable `Surface`. Its digest includes vertex and triangle ordering. `desk.snapshot(sid, expected_version=...)` reads geometry and diagnostics at the same version. `desk.trace(sid)` returns decision history. Use `desk.undo(sid)` to restore the parent geometry as a new revision.

Use `agentic_mesh.geometry.inspect(surface)` or `apply(surface, action)` for pure computation on a `Surface`. Its points have three finite coordinates and its triangles contain three zero-based vertex indices. The preview actions are `clean`, `compact` and `orient`. For an automated run equivalent to the CLI, call `agentic_mesh.workflow.run_file(path, out_dir, save_candidate=True)`. The file workflow reopens its export to check the geometry digest.

## Repair a saved Blender object

```python
from agentic_mesh import Workspace
from agentic_mesh.blender import import_object, export_object

desk = Workspace("blender-review")
state = import_object(desk, "input.blend", "Housing")
sid = state["session_id"]
proposal = desk.propose(sid, "orient")
if proposal["admissible"]:
    committed = desk.accept(sid, proposal["candidate_id"])
    export_object(desk, sid, "review.blend", accept_review=True,
                  expected_version=committed["version"])
```

Set `AGENTIC_MESH_BLENDER` to the executable path when needed. This route reads the base mesh in object-local coordinates. Winding edits on rich data require polygon, UV and material correspondence. Writeback can refuse changed source files, shape keys, custom normals or modifiers. Geometry-only writeback can retain the object transform while replacing its mesh.

## Branch, repair, verify and export

The advanced SDK supports in-memory `MeshData`, `RepairSession` and `RepairPolicy`. Use `WorkspaceManager` for persistent versions, branching, budgets and restoration. This runnable example uses only the base install. It creates a tetrahedron with a duplicate triangle, repairs a branch and writes a review candidate in a new local directory.

```python
from pathlib import Path
from tempfile import mkdtemp

import numpy as np
from mesh_repair_advanced.workspace import WorkspaceManager

folder = Path(mkdtemp(prefix="mesh-review-", dir=".")).resolve()
source = folder / "input.npz"
np.savez(source,
         vertices=[[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]],
         faces=[[0, 2, 1], [0, 1, 3], [1, 2, 3], [2, 0, 3], [0, 2, 1]])
manager = WorkspaceManager(folder / "workspace")
baseline = manager.open(str(source), backend="numpy")
branch = manager.fork(baseline["session_id"])
sid = branch["session_id"]
changed = manager.apply(sid, "clean", expected_version=branch["version"])
if changed["event"]["status"] != "accepted":
    raise RuntimeError(changed["event"]["reasons"])
version = changed["version"]
check = manager.verify(sid, options={"require_closed": True}, expected_version=version)
print(changed["result"]["status"], check["verification"]["status"])
candidate = manager.export(sid, folder / "candidate.npz",
                           accept_needs_review=True, expected_version=version)
print(candidate["output_path"])
```

A verification result describes the checks requested and the limits reached. A review export remains marked as a candidate. The [MCP hole-repair example](../examples/repair_triangular_hole.py) runs the corresponding session workflow in Blender and reopens the delivered geometry.

Use `mesh_repair_advanced.agent_tools.list_agent_tools()` and `dispatch_agent_tool(request, workspace_root=...)` for framework-neutral JSON tools with the original advanced names. The dispatcher accepts `{"name": ..., "arguments": {...}}` and returns `ok` with either `result` or `error`. The [migration guide](migration.md) covers the two public name translations. [External planner example](../examples/advanced/external_planner.py)
