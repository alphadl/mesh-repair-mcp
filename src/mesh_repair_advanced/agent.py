"""Bounded repair exploration with pluggable planners and honest stopping states."""

from __future__ import annotations
from copy import deepcopy
import json
import math
import time


def quality_key(diagnostics, policy):
    """Ordering of measured defects; not a semantic or photometric reward."""
    si = diagnostics.get("self_intersection_candidates")
    if si is None:
        si = int(diagnostics.get("self_intersection") is True)
    return (
        int(diagnostics.get("non_manifold_edges", 0))
        + int(diagnostics.get("non_manifold_vertices", 0)),
        int(si),
        int(diagnostics.get("boundary_edges", 0))
        if policy.get("require_closed")
        else 0,
        sum(
            int(diagnostics.get(k, 0))
            for k in (
                "degenerate_faces",
                "duplicate_faces",
                "duplicate_vertices",
                "unused_vertices",
            )
        ),
        int(diagnostics.get("inward_components", 0))
        + int(diagnostics.get("winding_consistent") is False),
    )


class RulePlanner:
    """A transparent baseline, not an LLM. Any propose(observation) can replace it."""

    def propose(self, observation):
        d = observation["diagnostics"]
        policy = observation["policy"]
        allowed = {
            x["name"]: x
            for x in observation["capabilities"]["operations"]
            if x["supported"] and x["permitted"]
        }
        attempts = observation.get("exploration_history", [])

        def tried(name):
            return sum(x.get("decision", {}).get("operation") == name for x in attempts)

        def proposal(name, parameters=None, reason=""):
            return {
                "action": "apply",
                "operation": name,
                "parameters": parameters or {},
                "reason": reason,
            }

        if (
            any(
                d.get(k, 0)
                for k in (
                    "duplicate_vertices",
                    "unused_vertices",
                    "degenerate_faces",
                    "duplicate_faces",
                )
            )
            and "clean" in allowed
            and not tried("clean")
        ):
            return proposal(
                "clean",
                reason="Remove invalid and duplicate geometry before structural repairs",
            )
        if (
            (d.get("inward_components", 0) or d.get("winding_consistent") is False)
            and "orient" in allowed
            and not tried("orient")
        ):
            return proposal("orient", reason="Correct detected winding defects")
        if (
            d.get("is_manifold") is False
            and "repair_non_manifold" in allowed
            and not tried("repair_non_manifold")
        ):
            return proposal(
                "repair_non_manifold",
                {"strategy": "split"},
                "Attempt explicitly authorized local manifold splitting",
            )
        if policy.get("require_closed") and d.get("boundary_edges", 0):
            if "solidify" in allowed and not tried("solidify"):
                from math import dist

                diagonal = dist(d["bounds_min"], d["bounds_max"])
                return proposal(
                    "solidify",
                    {"thickness": diagonal * 0.01, "offset": 0},
                    "Add an explicitly authorized thin wall",
                )
            if "fill_holes" in allowed and not tried("fill_holes"):
                return proposal(
                    "fill_holes", reason="Close boundaries required by the solid task"
                )
        if (
            d.get("self_intersection") is True
            and "fix_self_intersections" in allowed
            and tried("fix_self_intersections") < 3
        ):
            n = tried("fix_self_intersections")
            params = {}
            controls = allowed["fix_self_intersections"]["parameters"].get(
                "properties", {}
            )
            if "strength" in controls:
                params = {
                    "strength": (0.25, 0.45, 0.65)[n],
                    "iterations": 4,
                    "max_rounds": 12,
                }
            return proposal(
                "fix_self_intersections",
                params,
                "Try bounded local repair before surface reconstruction",
            )
        remaining = quality_key(d, policy)
        if (
            any(remaining[:4])
            and "voxel_remesh" in allowed
            and not tried("voxel_remesh")
        ):
            controls = allowed["voxel_remesh"]["parameters"].get("properties", {})
            params = {}
            if "voxel_size" in controls:
                params = {
                    "voxel_size": math.dist(d["bounds_min"], d["bounds_max"]) / 128
                }
            return proposal(
                "voxel_remesh",
                params,
                "Fallback reconstruction is permitted by this task",
            )
        if any(remaining):
            return {
                "action": "request_review",
                "reason": "No untried permitted repair can resolve the measured defects",
            }
        if d.get("self_intersection_check") == "triangle_clipping_float64":
            return {
                "action": "request_review",
                "reason": "Run mesh_verify with the task's acceptance criteria before delivery.",
            }
        if d.get("self_intersection_verified") is not True:
            return {
                "action": "request_review",
                "reason": "Measured defects resolved; remaining checks have limited coverage",
            }
        return {
            "action": "finish",
            "reason": "Measured geometric targets satisfied; semantic acceptance remains separate",
        }


def explore(manager, session_id, *, planner=None, max_iterations=8, auto_observe=False):
    from .planners import validate_plan

    if type(max_iterations) is not int or not 1 <= max_iterations <= 100:
        raise ValueError("max_iterations must be between 1 and 100")
    if type(auto_observe) is not bool:
        raise ValueError("auto_observe must be boolean")
    planner = planner or RulePlanner()
    if not hasattr(planner, "propose"):
        raise ValueError("planner must implement propose(observation)")
    history = []
    seen = set()
    stop = "iteration_budget"
    started = time.monotonic()
    observations = 0
    pending_images = None
    best = manager.get_result(session_id)
    best_key = quality_key(best["result"]["after"], best["result"]["policy"])
    best_version = best["version"]
    start_version = best_version
    start_session_id = session_id
    active_version = best_version
    for index in range(max_iterations):
        obs = manager.inspect(session_id, locate=True, limit=40)
        if obs["version"] != active_version:
            stop = "session_changed"
            break
        obs["exploration_history"] = deepcopy(history[-8:])
        if pending_images and pending_images["version"] == obs["version"]:
            obs["images"] += deepcopy(pending_images["images"])
        if obs["steps_remaining"] <= 0 and type(planner) is RulePlanner:
            stop = "action_budget"
            break
        if auto_observe and observations == 0:
            try:
                rendered = manager.observe(
                    session_id, views=["front", "three_quarter"], resolution=256
                )["images"]
                observations += 1
                obs["images"] += rendered
                pending_images = {"version": obs["version"], "images": rendered}
            except Exception as exc:
                obs["observation_error"] = str(exc)
        try:
            decision = validate_plan(planner.propose(obs))
        except Exception as exc:
            history.append({"iteration": index, "planner_error": str(exc)})
            stop = "planner_error"
            break
        action = decision["action"]
        row = {
            "iteration": index,
            "input_session_id": session_id,
            "input_version": obs["version"],
            "decision": deepcopy(decision),
        }
        if action in ("finish", "request_review"):
            row["computed_status"] = manager.get_result(session_id)["result"]["status"]
            history.append(row)
            stop = action
            break
        if action == "inspect":
            row["feedback"] = {
                k: v for k, v in obs.items() if k != "exploration_history"
            }
            history.append(row)
            if index and history[-2].get("decision", {}).get("action") == "inspect":
                stop = "repeated_observation"
                break
            continue
        if action == "observe":
            if observations >= 2:
                row["error"] = "observation budget exhausted"
                history.append(row)
                stop = "observation_budget"
                break
            try:
                row["feedback"] = manager.observe(
                    session_id, views=["front", "three_quarter"], resolution=256
                )
                observations += 1
                pending_images = {
                    "version": obs["version"],
                    "images": row["feedback"]["images"],
                }
            except Exception as exc:
                row["error"] = str(exc)
            history.append(row)
            continue
        if action == "verify":
            try:
                checked = manager.verify(
                    session_id,
                    options=decision.get("options"),
                    reference=decision.get("reference", "initial"),
                    expected_version=active_version,
                )
                verification = checked["verification"]
                row["feedback"] = {
                    "session_id": session_id,
                    "version": checked["version"],
                    "fingerprint": checked["fingerprint"],
                    "status": verification["status"],
                    "coverage": verification["coverage"],
                    "checks": verification["checks"],
                }
            except (ValueError, RuntimeError) as exc:
                row["error"] = str(exc)
                history.append(row)
                stop = "action_error"
                break
            history.append(row)
            continue

        needed = len(decision["operations"]) if action == "apply_batch" else 1
        if obs["steps_remaining"] < needed:
            row["error"] = "insufficient remaining action budget"
            history.append(row)
            stop = "action_budget"
            break
        if action in ("branch", "restore"):
            try:
                if action == "branch":
                    result = manager.fork(
                        session_id,
                        version=decision.get("version", active_version),
                        label=decision.get("label"),
                    )
                    session_id = result["session_id"]
                else:
                    result = manager.restore(
                        session_id, decision["version"], expected_version=active_version
                    )
                # An explicit branch or restore establishes a new comparison baseline.
                selected = manager.get_result(session_id)
                best_key = quality_key(
                    selected["result"]["after"], selected["result"]["policy"]
                )
                active_version = best_version = result["version"]
                pending_images = None
                row.update(
                    output_version=active_version,
                    output_session_id=session_id,
                    feedback=result,
                )
            except (ValueError, RuntimeError) as exc:
                row["error"] = str(exc)
                history.append(row)
                stop = "action_error"
                break
            history.append(row)
            continue

        signature = json.dumps(
            {
                "session": session_id,
                "fingerprint": obs["fingerprint"],
                "decision": {k: v for k, v in decision.items() if k != "reason"},
            },
            sort_keys=True,
            allow_nan=False,
        )
        if signature in seen:
            history.append(row)
            stop = "repeated_action_without_state_change"
            break
        seen.add(signature)
        if action == "apply_batch":
            response = manager.apply_batch(
                session_id, decision["operations"], expected_version=active_version
            )
        else:
            response = manager.apply(
                session_id,
                decision["operation"],
                decision.get("parameters", {}),
                region=decision.get("region"),
                expected_version=active_version,
            )
        active_version = response["version"]
        row.update(
            {"output_version": response["version"], "feedback": response["event"]}
        )
        history.append(row)
        report = response["result"]
        key = quality_key(report["after"], report["policy"])
        if response["event"]["status"] == "accepted" and (
            key < best_key
            or key == best_key
            and (response["event"].get("changed") or report["status"] == "ready")
        ):
            best_key = key
            best_version = response["version"]
    current = manager.get_result(session_id)
    # A failed attempt never replaces the best accepted candidate at the end.
    if current["version"] != active_version:
        # A decision in another client owns the new revision.
        best_version = current["version"]
        stop = "session_changed"
    elif current["version"] != best_version:
        manager.restore(session_id, best_version, expected_version=current["version"])
        current = manager.get_result(session_id)
    record = {
        "session_id": session_id,
        "start_session_id": start_session_id,
        "planner": type(planner).__name__,
        "stop_reason": stop,
        "iterations": len(history),
        "elapsed_seconds": time.monotonic() - started,
        "start_version": start_version,
        "selected_from_version": best_version,
        "current_version": current["version"],
        "history": history,
        "result": current["result"],
        "semantic_acceptance": False,
    }
    from .workspace import _json_write

    path = (
        manager.root
        / "explorations"
        / (str(session_id) + "-" + str(time.time_ns()) + ".json")
    )
    _json_write(path, record)
    record["trajectory_path"] = str(path)
    return record
