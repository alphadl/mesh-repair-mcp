"""Clean a tetrahedron and inspect a cavity. Save the results to evidence.json."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import subprocess

from agentic_mesh.blender import export_object, find_blender, import_object
from agentic_mesh.geometry import Surface
from agentic_mesh.workspace import Workspace
from agentic_mesh.workflow import demo


def nested_case(folder):
    # The inner shell is a cavity. Flipping every closed component outward
    # would turn its inner wall into a separate solid.
    outer = [(0, 0, 0), (4, 0, 0), (0, 4, 0), (0, 0, 4)]
    inner = [(0.5, 0.5, 0.5), (1, 0.5, 0.5), (0.5, 1, 0.5), (0.5, 0.5, 1)]
    outside = [(0, 2, 1), (0, 1, 3), (0, 3, 2), (1, 2, 3)]
    inside = [(a + 4, c + 4, b + 4) for a, b, c in outside]
    ws = Workspace(folder)
    session = ws.open(Surface(outer + inner, outside + inside))
    before = ws.inspect(session)
    try:
        proposal = ws.propose(session, "orient")
    except ValueError as exc:
        reason = str(exc)
    else:
        if proposal["admissible"]:
            raise AssertionError("Ambiguous shell orientation was permitted")
        reason = proposal["reasons"]
        ws.reject(session, proposal["candidate_id"])
    after = ws.inspect(session)
    assert before["digest"] == after["digest"] and after["version"] == 0
    return {
        "action": "orient",
        "reason": reason,
        "triangles": before["current"]["triangles"],
        "unchanged": True,
        "version": after["version"],
    }


def scene_case(folder):
    folder.mkdir()
    source = folder / "input.blend"
    exe = find_blender()
    if not exe:
        raise ValueError("Set AGENTIC_MESH_BLENDER to the Blender executable")
    subprocess.run(
        [
            exe,
            "-b",
            "--factory-startup",
            "--disable-autoexec",
            "--python-exit-code",
            "1",
            "--python",
            str(Path(__file__).with_name("blender_fixture.py")),
            "--",
            str(source),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    original_hash = hashlib.sha256(source.read_bytes()).digest()
    ws = Workspace(folder / "workspace")
    before = import_object(ws, source, "Inspection part")
    session = before["session_id"]
    edit = ws.propose(session, "orient")
    ws.accept(session, edit["candidate_id"])
    copied = export_object(ws, session, folder / "review.blend", accept_review=True)
    # Reinspect both objects from the saved blend file in new Blender processes.
    old = import_object(ws, copied["path"], "Inspection part")
    new = import_object(ws, copied["path"], copied["object_name"])
    assert old["digest"] == before["digest"] and new["digest"] == copied["digest"]
    assert (
        before["current"]["inward_shells"] == 1 and new["current"]["inward_shells"] == 0
    )
    assert copied["uv_layers"] == ["Print layout"] and copied["materials"] == [
        "Base coat",
        "Marking",
    ]
    assert hashlib.sha256(source.read_bytes()).digest() == original_hash
    return {
        "inward_before": 1,
        "inward_after": 0,
        "uv_layers": copied["uv_layers"],
        "materials": copied["materials"],
        "original_sha256_unchanged": True,
        "saved_objects_verified": 2,
        "output_status": copied["status"],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="New output directory")
    parser.add_argument(
        "--blender",
        action="store_true",
        help="Also compare the objects in a saved Blender scene",
    )
    args = parser.parse_args()
    root = args.directory
    root.mkdir(parents=True, exist_ok=False)
    run = demo(root / "cleanup")
    result = {
        "cleanup": {k: run[k] for k in ("before", "current", "status", "version")},
        "cavity": nested_case(root / "cavity"),
    }
    if args.blender:
        result["blender"] = scene_case(root / "scene")
    (root / "evidence.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
