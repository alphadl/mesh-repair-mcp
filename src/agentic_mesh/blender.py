"""Headless exchange with a named Blender object and a versioned workspace."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

from mesh_repair_advanced.runtime.runner import resolve_blender_executable

from .geometry import Surface


def _sha(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def find_blender():
    """Return the configured or locally installed Blender executable."""
    return resolve_blender_executable(os.getenv("AGENTIC_MESH_BLENDER") or None)


def _worker(request):
    executable = find_blender()
    if not executable:
        raise ValueError(
            "Set AGENTIC_MESH_BLENDER to your Blender executable or add blender to PATH"
        )
    with tempfile.TemporaryDirectory() as temp:
        job = Path(temp) / "job.json"
        reply = Path(temp) / "reply.json"
        job.write_text(json.dumps(request))
        argv = [
            executable,
            "-b",
            "--factory-startup",
            "--disable-autoexec",
            "--python-exit-code",
            "1",
            "--python",
            str(Path(__file__).with_name("_blender_job.py")),
            "--",
            str(job),
            str(reply),
        ]
        run = subprocess.run(argv, capture_output=True, text=True, timeout=120)
        if run.returncode or not reply.exists():
            raise ValueError("Blender job failed: " + (run.stdout + run.stderr)[-1400:])
        result = json.loads(reply.read_text())
        if "error" in result:
            raise ValueError(result["error"])
        return result


def import_object(workspace, blend_file, object_name):
    """Snapshot the base mesh in object-local coordinates; pin the source file."""
    source = Path(blend_file).expanduser().resolve(strict=True)
    if source.suffix.lower() != ".blend":
        raise ValueError("Select a local .blend file")
    fingerprint = _sha(source)
    receipt = dict(blend_file=str(source), object_name=object_name, sha256=fingerprint)
    snapshot = _worker(dict(action="read", **receipt))
    if _sha(source) != fingerprint:
        raise ValueError("Blender source changed during inspection")
    mesh = Surface(snapshot["points"], snapshot["triangles"])
    session_id = workspace.open(mesh)
    folder = workspace.root / "blender-sources"
    folder.mkdir(exist_ok=True)
    with (folder / (session_id + ".json")).open("x") as out:
        json.dump(receipt, out)
    return workspace.inspect(session_id)


def export_object(
    workspace,
    session_id,
    output,
    accept_review=False,
    geometry_only=False,
    *,
    expected_version=None,
):
    """Write a new scene with a distinct object; preserve the pinned source."""
    mesh, state = workspace.snapshot(session_id, expected_version=expected_version)
    if type(accept_review) is not bool or type(geometry_only) is not bool:
        raise ValueError("Review and geometry-only options must be booleans")
    if state["status"] != "ready" and not accept_review:
        raise ValueError("Candidate needs review; accept_review must be explicit")
    receipt = workspace.root / "blender-sources" / (state["session_id"] + ".json")
    if not receipt.is_file():
        raise ValueError("Session does not contain a Blender object receipt")
    origin = json.loads(receipt.read_text())
    source = Path(origin["blend_file"])
    target = Path(output).expanduser().absolute()
    if target.suffix.lower() != ".blend" or target.exists() or target.is_symlink():
        raise ValueError("Choose a new .blend output path")
    if _sha(source) != origin["sha256"]:
        raise ValueError("Source file changed since its snapshot")
    target.parent.mkdir(parents=True, exist_ok=True)
    # Stage in the final directory so Blender's relative texture links remain valid.
    with tempfile.NamedTemporaryFile(
        dir=target.parent, prefix=".mesh-copy-", suffix=".blend"
    ) as staged:
        response = _worker(
            dict(
                action="copy",
                points=mesh.points,
                triangles=mesh.triangles,
                geometry_only=geometry_only,
                destination=staged.name,
                **origin,
            )
        )
        check = Surface(response.pop("points"), response.pop("triangles"))
        if check.digest != mesh.digest or _sha(source) != origin["sha256"]:
            raise ValueError("Saved object or source file changed during export")
        os.link(staged.name, target)
    return {
        **response,
        "path": str(target),
        "version": state["version"],
        "digest": mesh.digest,
        "status": state["status"],
    }
