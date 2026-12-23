"""Optional offline geometry attachment for a checked STL. No STL metadata travels with it."""

import base64
import hashlib
import json
from pathlib import Path

import numpy as np

from mesh_repair_advanced.models import MeshData
from mesh_repair_advanced.stl import decode_stl

MAX_BYTES = 4 * 1024 * 1024
MAX_FACES = 32_000


def _spacing(result, origin, scale, top):
    holes = result.get("checks", {}).get("holes", {})
    measurements = holes.get("measurements", [])
    if len(measurements) != 2 or holes.get("spacing_status") not in ("pass", "fail"):
        return None
    centers = np.array([[*m["center"], top] for m in measurements], dtype=float)
    values = [
        float(holes[k])
        for k in ("measured_spacing", "spacing_error", "spacing_tolerance")
    ]
    if centers.shape != (2, 3) or not np.isfinite(values).all() or min(values) < 0:
        return None
    projected = (centers - origin) / scale
    if not np.isfinite(projected).all() or (np.abs(projected) > 1).any():
        return None
    return {
        "centers": projected.tolist(),
        "distance": values[0],
        "error": values[1],
        "tolerance": values[2],
        "status": holes["spacing_status"],
    }


def _model(stl, result):
    if stl.suffix.lower() != ".stl" or not stl.is_file() or stl.is_symlink():
        return None
    with stl.open("rb") as stream:
        data = stream.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        return None
    solids, _ = decode_stl(data)
    if len(solids) != 1:
        return None
    _, vertices, faces = solids[0]
    if len(faces) > MAX_FACES:
        return None
    vertices[vertices == 0] = 0.0  # Match the STL adapter's signed-zero normalization.
    mesh = MeshData(vertices, faces)
    fingerprint = mesh.fingerprint()
    if result.get("fingerprint") != fingerprint:
        return None
    with np.errstate(over="raise", invalid="raise", divide="raise"):
        low, high = vertices.min(axis=0), vertices.max(axis=0)
        extent = high - low
        scale = float(extent.max()) / 2
        if not scale:
            return None
        origin = low + extent / 2
        return {
            "vertices": ((vertices - origin) / scale).tolist(),
            "faces": faces.tolist(),
            "extent": extent.tolist(),
            "fingerprint": fingerprint[:12],
            "spacing": _spacing(result, origin, scale, high[2]),
            "units": "mm" if result.get("units") == "mm" else "STL units",
            "status": result["status"],
        }


def write_preview(stl: Path, result: dict, destination: Path) -> bool:
    """Write a new preview only when the current geometry matches the checked mesh."""
    try:
        if result.get("status") not in ("ready", "failed", "needs_review"):
            return False
        model = _model(stl, result)
        if not model:
            return False
        scripts = Path(__file__).resolve().parent
        template = (scripts / "action_preview.html").read_text(encoding="utf-8")
        renderer = scripts.parent / "examples/visual_gallery/viewer/mesh.js"
        # Keep untrusted file names, STL headers and arbitrary report strings out of the page.
        payload = json.dumps(model, allow_nan=False, separators=(",", ":")).replace(
            "<", r"\u003c"
        )
        page = template.replace("/*RENDERER*/", renderer.read_text(encoding="utf-8"))
        page = page.replace("/*MODEL*/", payload)
        script = page.split("<script>", 1)[1].split("</script>", 1)[0]
        digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode(
            "ascii"
        )
        with destination.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(page.replace("SCRIPT_HASH", digest))
        return True
    except (OSError, ValueError, ArithmeticError, AttributeError, KeyError, TypeError):
        return False
