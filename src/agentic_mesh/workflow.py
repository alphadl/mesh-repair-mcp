"""Small deterministic planner shared by the command line and Python."""

from pathlib import Path
from tempfile import mkdtemp
import json

from .geometry import Surface
from .io import load_mesh, save_mesh
from .workspace import Workspace


def _directory(out_dir):
    if out_dir is None:
        return Path(mkdtemp(dir=Path.cwd(), prefix="mesh-run-"))
    directory = Path(out_dir).expanduser().absolute()
    directory.mkdir(parents=True, exist_ok=False)
    return directory


def _review(mesh, directory, save_candidate):
    desk = Workspace(directory / "workspace")
    session = desk.open(mesh)
    notes = []
    for action in ("clean", "orient"):
        state = desk.inspect(session)
        facts = state["current"]
        if action == "clean" and not any(
            facts[k] for k in ("duplicate_faces", "degenerate_faces", "unused_vertices")
        ):
            continue
        if action == "orient" and not (
            facts["winding_conflicts"] or facts["inward_shells"]
        ):
            continue
        try:
            proposal = desk.propose(session, action)
        except ValueError as exc:
            # Record refused edits in the report even if the kernel couldn't construct a candidate.
            notes.append({"action": action, "reason": str(exc)})
            continue
        if proposal["admissible"]:
            desk.accept(session, proposal["candidate_id"])
        else:
            desk.reject(session, proposal["candidate_id"])
            notes.append({"action": action, "reason": proposal["reasons"]})
    selected, report = desk.snapshot(session)
    report.update(
        workspace=str(desk.root),
        trace=desk.trace(session),
        planner_notes=notes,
        output=None,
    )
    if save_candidate:
        report["output"] = str(save_mesh(selected, directory / "candidate.obj"))
    (directory / "report.json").write_text(
        json.dumps(report, indent=2, allow_nan=False) + "\n"
    )
    return report


def run_file(source, out_dir=None, save_candidate=False):
    """Repair a geometry asset in a new workspace, with optional candidate export."""
    mesh = load_mesh(Path(source).expanduser())
    return _review(mesh, _directory(out_dir), save_candidate)


def demo(out_dir=None):
    directory = _directory(out_dir)
    mesh = Surface(
        [(0, 0, 0), (2, 0, 0), (0, 1, 0), (0, 0, 1), (2, 2, 2)],
        [(0, 1, 2), (0, 3, 1), (0, 2, 3), (1, 3, 2), (0, 1, 2)],
    )
    save_mesh(mesh, directory / "input.obj")
    return _review(mesh, directory, True)
