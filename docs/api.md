# Python API

For verified exports use [Auto](auto.md). The [decision guide](compatibility.md) explains when to use the original, the geometry copy or the render file.

For the same cleanup and orientation checks as `mesh-repair run`, call `run_file` from a checkout with the package installed. Choose a new output directory for each run.

```python
from agentic_mesh.workflow import run_file

report = run_file("examples/meshes/inverted-tetrahedron.obj", "first-repair", save_candidate=True)
print(report["output"], report["status"])
```

The directory contains the candidate OBJ, `report.json` and the workspace. The exporter checks the saved geometry digest before publishing the OBJ. On this fixture the duplicate face is removed and winding is corrected. The result still needs review because this workflow leaves self-intersection unmeasured.

## Clean a GLB on a review copy

```python
from mesh_repair_advanced.glb import run_glb

result = run_glb("model.glb", "review", review=True)
copy = result["candidate"]
if copy:
    print(copy["path"], copy["residual_risks"], copy["readback"]["indexed"])
else:
    print(result["withheld_reason"])
```

Use a new folder for each call. This opt-in mode cannot produce a strict
delivery verdict. Use `strict=True` separately when closed geometry is required.
[Permitted index edits and limits](glb.md#make-an-index-cleanup-copy-for-review)

## Preview an edit

Use `Workspace` when you want to see a candidate before committing it. This example removes a duplicate face and prints the triangle count before and after the proposed edit.

```python
from agentic_mesh import Workspace
from agentic_mesh.io import load_mesh

workspace = Workspace("review-workspace")
session = workspace.open(load_mesh("examples/meshes/inverted-tetrahedron.obj"))
state = workspace.inspect(session)
edit = workspace.propose(session, "clean", expected_version=state["version"])
print(state["current"]["triangles"], edit["preview"]["triangles"])  # 5 4

if edit["admissible"]:
    workspace.accept(session, edit["candidate_id"])
else:
    workspace.reject(session, edit["candidate_id"])
print(session, workspace.inspect(session)["review_reasons"])
```

An MCP client pointed at the same workspace can resume this session. To read geometry and diagnostics together, use `surface, report = workspace.snapshot(session)`. Use `workspace.trace(session)` for decision history and `workspace.undo(session)` to restore the parent geometry as a new revision.

For in-memory work, use `Surface` from `agentic_mesh` and `inspect` or `apply` from `agentic_mesh.geometry`. A surface stores finite XYZ points and triangles of three zero-based vertex indices. The supported preview actions are `clean`, `compact` and `orient`.

## Write a Blender review copy

The repository includes a fixture with inward-facing triangles, two materials and a UV layer. From the checkout, create a scene at a new path. Set `AGENTIC_MESH_BLENDER` to the Blender executable first. [Finding the executable](release.md#blender-checks)

```sh
"$AGENTIC_MESH_BLENDER" -b --factory-startup --disable-autoexec --python-exit-code 1 --python examples/blender_fixture.py -- input.blend
```

```python
from agentic_mesh import Workspace
from agentic_mesh.blender import import_object, export_object

workspace = Workspace("blender-review")
state = import_object(workspace, "input.blend", "Inspection part")
session = state["session_id"]
edit = workspace.propose(session, "orient", expected_version=state["version"])
if edit["admissible"]:
    accepted = workspace.accept(session, edit["candidate_id"])
    copy = export_object(workspace, session, "review.blend", accept_review=True,
                         expected_version=accepted["version"])
    print(copy["object_name"], copy["path"])
else:
    workspace.reject(session, edit["candidate_id"])
    print(edit["reasons"])
```

The new scene contains the source object and a review copy. The snapshot uses object-local coordinates. Writing changed winding back to a textured mesh requires the original triangle and corner correspondence. Custom normals, shape keys or modifiers can prevent writeback. The source file must still match its original hash. [Blender attribute guide](attribute-audit.md)

## Branch, repair and verify

The advanced SDK provides `MeshData`, `RepairPolicy` and `RepairSession` for in-memory work. Use `WorkspaceManager` to keep a session on disk. This example uses the base install. It repairs a branch of a tetrahedron with a duplicate triangle, checks closure and exports the candidate.

```python
from pathlib import Path
from tempfile import mkdtemp

import numpy as np
from mesh_repair_advanced.workspace import WorkspaceManager

folder = Path(mkdtemp(prefix="mesh-review-", dir=".")).resolve()
source = folder / "input.npz"
np.savez(
    source,
    vertices=[[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]],
    faces=[[0, 2, 1], [0, 1, 3], [1, 2, 3], [2, 0, 3], [0, 2, 1]],
)

manager = WorkspaceManager(folder / "workspace")
original = manager.open(str(source), backend="numpy")
branch = manager.fork(original["session_id"])
session = branch["session_id"]
edit = manager.apply(session, "clean", expected_version=branch["version"])
if edit["event"]["status"] != "accepted":
    raise RuntimeError(edit["event"]["reasons"])

version = edit["version"]
check = manager.verify(session, options={"require_closed": True}, expected_version=version)
print(edit["result"]["status"], check["verification"]["status"])
candidate = manager.export(session, folder / "candidate.npz",
                           expected_version=version, accept_needs_review=True)
print(candidate["output_path"])
```

The first printed status is the repair session's verdict. The second covers the independent checks requested for this revision. To make geometric requirements apply at export, set `acceptance` when opening the session. [Delivery checks](delivery.md)

For JSON calls from Python, `mesh_repair_advanced.agent_tools.dispatch_agent_tool(request, workspace_root=...)` accepts a dictionary with `name` and `arguments`. It returns `ok` and either `result` or `error`. `list_agent_tools()` in the same module returns its tool names and schemas. Two names differ on the unified MCP server. [Name mapping](migration.md) · [Runnable MCP example](../examples/repair_triangular_hole.py)
