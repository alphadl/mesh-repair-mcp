"""Count optional repair calls separately from matching, verified deliveries."""

from collections import Counter
import re
from pathlib import Path


ADOPTION = Path(__file__).with_name("repair-adoption.json")


def requested(event):
    """An inspection alone never earns repair credit."""
    tool = event["tool"]
    return event["original"] and (
        tool == "mesh_fix"
        or (tool == "mesh_auto_repair" and event["mode"] == "repair")
        or (tool == "mesh_glb_audit" and event["repair"])
    )


def matched(result):
    """Require a verified candidate observed before the accepted delivery."""
    if not result["correct"] or not result["delivered"]:
        return False
    for event in result["trace"]:
        if (not requested(event) or event["error"]
                or event.get("candidate_sha256") != result["artifact_sha256"]
                or event["delivery_present"]):
            continue
        if event["tool"] == "mesh_auto_repair":
            if event["status"] == "ready" and event["export_verified"]:
                return True
        if event["tool"] == "mesh_glb_audit":
            if event["strict"] and event["delivery_status"] == "ready":
                return True
    return False


def summarize(rows, side):
    repairs = [r[side] for r in rows if r["expected"] == "repair"]
    stl = [r[side] for r in rows if r["expected"] == "repair" and r["format"] == "stl"]
    controls = [r[side] for r in rows if r["expected"] != "repair"]
    results = [r[side] for r in rows]
    calls = [event for result in results for event in result["trace"]]
    return dict(
        correct=sum(r["correct"] for r in results),
        stl_attempted=sum(any(map(requested, r["trace"])) for r in stl),
        stl_matched=sum(map(matched, stl)),
        matched=sum(map(matched, repairs)),
        controls_attempted=sum(any(map(requested, r["trace"])) for r in controls),
        false_releases=sum(r["delivered"] and not r["correct"] for r in results),
        calls=len(calls), rejected=sum(c["error"] for c in calls),
        submissions=sum(r["submissions"] for r in results),
        script_chars=sum(r["script_chars"] for r in results),
    )


def validate(data):
    """Recount public rows and require the same tasks and budgets in each comparison."""
    def require(value, message):
        if not value:
            raise ValueError(message)

    def digest(value):
        return isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value)

    require(data["protocol"] == "isolated-variants-v1" and digest(data["trial_id"])
            and data["limits"] == {"python_submissions": 12, "seconds": 240}, "trial")
    reference = data["full"]
    require([r["id"] for r in reference] == [f"{i:02d}" for i in range(1, 13)]
            and len({r["input_sha256"] for r in reference}) == 12
            and Counter(r["expected"] for r in reference) == {"repair": 4, "preserve": 5, "withhold": 3},
            "incomplete main trial")
    followup = [r for r in reference if r["id"] in {"01", "04", "05", "07", "10"}]
    for group in ("full", "auto", "startup"):
        rows = data[group]
        expected = followup if group == "auto" else reference
        require(len(rows) == len(expected), "incomplete comparison")
        require(sum(r["expected"] == "repair" and r["format"] == "stl" for r in rows) == 3,
                "STL denominator")
        for row, task in zip(rows, expected):
            label = f'{group} {task["id"]}'
            require(digest(row["input_sha256"]) and digest(row["request_sha256"])
                    and all(row[k] == task[k] for k in ("id", "expected", "format", "group",
                                                       "input_sha256", "request_sha256")), label)
            for side in ("before", "after"):
                r = row[side]
                require(0 <= r["failed_submissions"] <= r["submissions"] <= 12
                        and r["script_chars"] > 0 and type(r["correct"]) is bool, label)
                require(digest(r["artifact_sha256"]) if r["delivered"]
                        else r["artifact_sha256"] is None, label)
                if r["correct"]:
                    require(r["unchanged"] and r["delivered"] == (row["expected"] != "withhold")
                            and r["decision"] == ("deliver" if r["delivered"] else "withhold"), label)
                    if row["expected"] == "preserve":
                        require(row["input_sha256"] == r["artifact_sha256"], label)
                for event in r["trace"]:
                    require(type(event["error"]) is bool and type(event["original"]) is bool, label)
                    if "candidate_sha256" in event:
                        require(digest(event["candidate_sha256"])
                                and type(event["delivery_present"]) is bool, label)
        for side in ("before", "after"):
            require(summarize(rows, side) == data["summary"][group][side], f"{group} {side} totals")
