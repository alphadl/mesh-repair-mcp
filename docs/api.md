# Python API

```python
from agentic_mesh import Surface, Workspace
from agentic_mesh.io import load_mesh

desk = Workspace("review-workspace")
session = desk.open(load_mesh("examples/meshes/inverted-tetrahedron.obj"))
proposal = desk.propose(session, "clean")
print(proposal["preview"], proposal["reasons"])
if proposal["admissible"]:
    desk.accept(session, proposal["candidate_id"])
else:
    desk.reject(session, proposal["candidate_id"])
print(desk.inspect(session)["review_reasons"])
```

`desk.surface(session)` returns immutable points and triangles. `desk.snapshot(session)` reads the surface and its inspection at the same revision. If you already reviewed revision 2, use `desk.snapshot(session, expected_version=2)` to refuse a newer revision. `desk.trace(session)` returns the decision history. `desk.undo(session)` restores the parent geometry as a new revision and invalidates proposals bound to the old revision.

Build a Surface from rows of three finite coordinates and zero-based integer triangle indices. From a Surface, use `agentic_mesh.geometry.inspect` and `apply(surface, "clean")` for read-only diagnostics and pure transformations. The three action names are `clean`, `compact` and `orient`. Surface digests include vertex and triangle order.

Use `agentic_mesh.workflow.run_file(path, out_dir, save_candidate=True)` for the same flow as the CLI. Export verification reopens the file and checks its digest. A successful command can return a reviewable candidate with outstanding checks; inspect the report’s status and review reasons.

## Blender

```python
from agentic_mesh.blender import import_object, export_object

state = import_object(desk, "input.blend", "Inspection part")
sid = state["session_id"]
proposal = desk.propose(sid, "orient")
if proposal["admissible"]:
    committed = desk.accept(sid, proposal["candidate_id"])
    # After reviewing that revision, create a separate scene with both objects.
    export_object(desk, sid, "review.blend", accept_review=True,
                  expected_version=committed["version"])
```

Base mesh coordinates are object-local; the adapter snapshots on-disk scenes. Geometry-only copies preserve the object transform while replacing the mesh data. Winding edits on rich data require supported correspondence and may refuse custom normals, shape keys or modifiers. A stale source hash, unsupported attribute layout, changed indices or an existing output file can cause a refusal. The returned path, object name, version and digest identify the saved candidate.
