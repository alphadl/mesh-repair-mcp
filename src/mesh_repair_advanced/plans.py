"""Bind simple plate requests to reproducible, mesh-independent checks."""

from __future__ import annotations

from hashlib import sha256
import json
import math

from .intent import extract_requirements


def _encode(obj):
    return json.dumps(
        obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode("utf-8")


def make_plan(requirements):
    """Read no geometry. An incomplete drawing never becomes a geometry-only pass."""
    result = extract_requirements(requirements)
    if result["status"] != "ready":
        return {
            "status": "needs_review",
            "reason": "incomplete_requirements",
            "questions": result["questions"],
            "plan": None,
            "output_path": None,
        }
    plan = {
        "schema": "mesh-repair/plate-v1",
        "requirements": requirements,
        "units": result["units"],
        "acceptance": result["acceptance"],
    }
    plan["id"] = sha256(_encode(plan)).hexdigest()
    return {"status": "planned", "plan": plan}


def validate_plan(plan, expected_plan_id=None):
    """Recompile rather than trusting an editable list of constraints."""
    if not isinstance(plan, dict) or not isinstance(plan.get("requirements"), str):
        raise ValueError(
            "Use the plan object returned by mesh-repair plan or mesh_check."
        )
    fresh = make_plan(plan["requirements"])["plan"]
    if fresh is None or _encode(fresh) != _encode(plan):
        raise ValueError("The plan does not match the original drawing instructions.")
    if expected_plan_id is not None and expected_plan_id != fresh["id"]:
        raise ValueError("Plan ID mismatch. Restore the original requirements.")
    return fresh


def resolve_drawing(acceptance, profile, plan, requirements, expected_plan_id):
    """Return a clean options dictionary and optional evidence or a review request."""
    if sum(x is not None for x in (acceptance, plan, requirements)) > 1:
        raise ValueError("Choose exactly one of acceptance, requirements or plan.")
    if requirements is not None:
        reply = make_plan(requirements)
        if reply["status"] != "planned":
            return None, reply
        plan = reply["plan"]
    if plan is None:
        if expected_plan_id is not None:
            raise ValueError("expected_plan_id requires a plan or requirements.")
        return acceptance, {}
    if profile != "solid":
        raise ValueError("Plate requirements apply to solids only.")
    checked = validate_plan(plan, expected_plan_id)
    return checked["acceptance"], {"plan_id": checked["id"], "units": checked["units"]}


def _measurement(reading, target, key, *, spacing=None):
    """Report the rim responsible for this particular tolerance miss."""
    if "upper_rim" not in reading:
        return {"measured": reading[key]}
    lower, upper = reading[key], reading["upper_rim"][key]
    if spacing is not None:
        use_upper = spacing["measured_spacing"] != spacing["lower_spacing"]
    elif key == "center":
        use_upper = math.dist(upper, target[key]) > math.dist(lower, target[key])
    else:
        use_upper = abs(upper - target[key]) > abs(lower - target[key])
    return {"measured": upper if use_upper else lower, "rim": "upper" if use_upper else "lower"}


def corrections(report, options):
    """Suggest edits to declared CAD parameters only. Never rewrite the targets."""
    edits = []
    holes = report["checks"].get("holes", {})
    targets = options.get("expected_holes", [])
    if (
        holes.get("status") != "fail"
        or report["unknown_checks"]
        or report["failed_checks"] != ["holes"]
        or len(holes.get("measurements", [])) != len(targets)
    ):
        return edits
    for reading in holes.get("measurements", []):
        i = reading["expected_index"]
        target = targets[i]
        for key in ("center", "diameter"):
            if reading[key + "_error"] > reading["tolerance"]:
                edits.append(
                    {
                        "hole_index": i,
                        "parameter": key,
                        **_measurement(reading, target, key),
                        "target": target[key],
                        "tolerance": reading["tolerance"],
                    }
                )
    # Individual centers can each pass while their combined pitch fails.
    # Restore both nominal centers instead of assigning blame to either one.
    if holes.get("spacing_status") == "fail" and not any(
        e["parameter"] == "center" for e in edits
    ):
        for reading in holes["measurements"]:
            i = reading["expected_index"]
            edits.append(
                {
                    "hole_index": i,
                    "parameter": "center",
                    **_measurement(reading, targets[i], "center", spacing=holes),
                    "target": targets[i]["center"],
                    "tolerance": reading["tolerance"],
                    "reason": "pair_spacing",
                }
            )
    return edits
