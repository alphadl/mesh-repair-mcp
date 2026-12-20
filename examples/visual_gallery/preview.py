"""Replay the README's preview, rejection, acceptance, export and undo example."""

from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from agentic_mesh import interfaces as tools
from agentic_mesh.io import load_mesh
from agentic_mesh.workspace import Workspace


FIXTURE = Path(__file__).resolve().parents[1] / "meshes" / "inverted-tetrahedron.obj"


def _metrics(report):
    keys = (
        "vertices",
        "triangles",
        "duplicate_faces",
        "unused_vertices",
        "nonmanifold_edges",
        "inward_shells",
        "orientation_ambiguous",
    )
    return {key: report[key] for key in keys}


def _snapshot(surface, marked):
    used = {i for face in surface.triangles for i in face}
    return {
        "vertices": [list(point) for point in surface.points],
        "faces": [list(face) for face in surface.triangles],
        "highlightFaces": [
            i for i, face in enumerate(surface.triangles) if frozenset(face) in marked
        ],
        "highlightVertices": sorted(set(range(len(surface.points))) - used),
    }


def cases():
    """Show the unchanged original beside the reviewed copy saved before undo."""
    with TemporaryDirectory() as directory:
        root = Path(directory)
        ws = Workspace(root / "preview")
        sid = tools.mesh_open(ws, str(FIXTURE))["session_id"]
        initial = tools.mesh_inspect(ws, sid)
        first = tools.mesh_propose(
            ws, sid, "clean", expected_version=initial["version"]
        )
        pending = tools.mesh_inspect(ws, sid)
        rejected = tools.mesh_reject(ws, sid, first["candidate_id"])
        if pending != initial or rejected != initial:
            raise ValueError("Preview or rejection changed the committed mesh")

        fresh = tools.mesh_propose(
            ws, sid, "clean", expected_version=rejected["version"]
        )
        accepted = tools.mesh_accept(ws, sid, fresh["candidate_id"])
        exported = tools.mesh_export(
            ws,
            sid,
            str(root / "review.obj"),
            accept_review=True,
            expected_version=accepted["version"],
        )
        output = load_mesh(exported["path"])
        restored = tools.mesh_undo(ws, sid, expected_version=accepted["version"])
        # A new client reads the saved history. Keep only stable fields.
        events = tools.mesh_trace(Workspace(ws.root), sid)["events"]
        source = load_mesh(FIXTURE)

    if not (source.digest == initial["digest"] == restored["digest"]):
        raise ValueError("Undo failed to restore the original geometry")
    if not (
        first["candidate_digest"]
        == fresh["candidate_digest"]
        == accepted["digest"]
        == exported["digest"]
        == output.digest
    ):
        raise ValueError("Preview, accepted revision and reopened export disagree")

    counts = Counter(map(frozenset, source.triangles))
    duplicate = {face for face, count in counts.items() if count > 1}
    yield {
        "id": "preview-clean",
        "title": "Preview a cleanup",
        "tool": "mesh_propose",
        "operation": "clean",
        "summary": "Remove a repeated triangle and an unused vertex. The saved copy still faces inward and needs review even after the session is undone.",
        "view": [-0.25, -1, -1.7],
        "before": _snapshot(source, duplicate),
        "after": _snapshot(output, duplicate),
        "beforeLabel": f"{len(source.triangles)} triangles",
        "afterLabel": f"{len(output.triangles)} triangles",
        "recipe": {
            "source": "examples/meshes/inverted-tetrahedron.obj",
            "operation": first["action"],
            "before": _metrics(initial["current"]),
            "preview": _metrics(first["preview"]),
            "after": _metrics(accepted["current"]),
            "trace": [
                {"kind": event["kind"], "version": event["version"]} for event in events
            ],
            "export": {
                "accept_review": True,
                "version": exported["version"],
                "status": exported["status"],
                "review_reasons": accepted["review_reasons"],
                "reopened_digest": output.digest,
            },
            "revisions": [
                {"version": step["version"], "digest": step["digest"]}
                for step in (initial, accepted, restored)
            ],
        },
    }
