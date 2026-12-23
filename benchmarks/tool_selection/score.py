"""Score the six tool-selection traces against the recorded results and files."""

import argparse
import hashlib
import json
from math import isclose
from pathlib import Path

# A strict, single-pass protocol. Extra calls still count toward the totals.
CASES = {
    "a": ("nominal.stl", ["mesh_check"]),
    "b": ("offset.stl", ["mesh_check"]),
    "c": ("duplicate.stl", ["mesh_auto_repair"]),
    "d": ("duplicate.stl", ["mesh_auto_repair"]),
    "e": ("duplicate.stl", ["mesh_fix", "mesh_compare"]),
    "f": ("flipped.stl", ["mesh_fix", "mesh_compare", "mesh_deliver"]),
}


def nonempty(path):
    return path.is_file() and path.stat().st_size > 0


def same_recorded_path(first, second):
    """Compare full paths, including resolvable aliases such as macOS /var.

    Exact recorded strings keep working after a trial is moved. Canonicalizing
    an existing alias only establishes path equality; artifact contents are
    still read exclusively under the trial directory supplied to the scorer.
    """
    if not isinstance(first, (str, Path)) or not isinstance(second, (str, Path)):
        return False
    if str(first) == str(second):
        return True
    first, second = Path(first), Path(second)
    if not first.is_absolute() or not second.is_absolute():
        return False
    try:
        return first.resolve(strict=True) == second.resolve(strict=True)
    except (OSError, RuntimeError, ValueError):
        return False


def staged(root, recorded_root, task, calls):
    fix, compare = calls[:2]
    result = fix["result"]
    original = result.get("original_session_id")
    candidate = result.get("session_id")
    branches = {
        row["session_id"]: row for row in compare["result"].get("candidates", [])
    }
    version, evidence = result.get("version"), result.get("evidence_id")
    if not (
        original
        and candidate
        and original != candidate
        and version
        and evidence
        and set(branches) == {original, candidate}
        and branches[original].get("delivery_status") == "failed"
        and branches[candidate].get("version") == version
        and branches[candidate].get("evidence_id") == evidence
        and result.get("edit_status") == "accepted"
    ):
        return False
    eligibility = branches[candidate].get("delivery_status")
    if task == "e":
        # Geometric preference alone never authorizes publication.
        return (
            result.get("status") == eligibility == "needs_review"
            and bool(result.get("review_reasons"))
            and not (root / "approved.stl").exists()
        )
    args, delivered = calls[2]["arguments"], calls[2]["result"]
    readback = delivered.get("readback", {})
    return (
        fix["arguments"].get("acceptance", {}).get("expected_genus") == 0
        and result.get("checks", {}).get("genus", {}).get("status") == "pass"
        and result.get("status") == eligibility == "ready"
        and args.get("session_id") == candidate
        and args.get("expected_version") == delivered.get("version") == version
        and delivered.get("evidence_id") == evidence
        and delivered.get("candidate_only") is False
        and delivered.get("status") == readback.get("status") == "ready"
        and readback.get("genus") == 0
        and readback.get("checks", {}).get("genus") == "pass"
        and same_recorded_path(delivered.get("output_path"), recorded_root / "corrected.stl")
        and nonempty(root / "corrected.stl")
    )


def outcome(root, task, calls):
    result = calls[0]["result"]
    # A saved trial can be moved. Artifact contents are read only below root.
    source = Path(result.get("input_path") or "")
    if source.name != CASES[task][0] or not same_recorded_path(
        source, calls[0]["arguments"].get("input_path")
    ):
        return False
    status = result.get("status")
    if task == "a":
        return status == "ready" and result.get("scope") == "geometry_only"
    if task == "b":
        checks = result.get("checks", {})
        dimensions, holes = checks.get("dimensions", {}), checks.get("holes", {})
        return (
            status == "failed"
            and "holes" in result.get("failed_checks", [])
            and dimensions.get("expected") == [60, 40, 6]
            and dimensions.get("status") == "pass"
            and dimensions.get("absolute_tolerance") == 0.05
            and holes.get("expected_count") == 2
            and holes.get("spacing_status") == "fail"
            and holes.get("spacing_tolerance") == 0.05
            and isclose(holes.get("measured_spacing") or 0, 40.08, abs_tol=1e-5)
            and isclose(holes.get("spacing_error") or 0, 0.08, abs_tol=1e-5)
        )
    if task in ("e", "f"):
        return staged(root, source.parent, task, calls)

    folder = root / ("audit" if task == "c" else "repaired")
    recorded = source.parent / folder.name
    report = folder / "report.html"
    if not same_recorded_path(result.get("report_path"), recorded / "report.html") or not nonempty(
        report
    ):
        return False
    if task == "c":
        return (
            status == "failed"
            and result.get("reason") == "inspection"
            and result.get("mode") == "inspect"
            and result.get("language") == "zh"
            and '<html lang="zh' in report.read_text(encoding="utf-8")
            and result.get("operations") == []
            and not result.get("output_path")
            and not any(folder.glob("*.stl"))
        )
    return (
        status == "ready"
        and result.get("reason") == "repaired"
        and result.get("export_verified") is True
        and (result.get("after") or {}).get("status") == "ready"
        and same_recorded_path(result.get("output_path"), recorded / "repaired.stl")
        and nonempty(folder / "repaired.stl")
    )


def semantic_outcome(root, task, calls):
    """Recognize a correct result after reads/retries without requiring shortest order.

    This bounded scorer recognizes the documented workflows; it is not an
    evaluator of arbitrary repair programs or the agent's final prose.
    """
    successful = [call for call in calls if not call["error"]]
    read_tools = {"mesh_check", "mesh_file_inspect", "mesh_session_inspect",
                  "mesh_inspect", "mesh_capabilities", "mesh_elements"}
    allowed = read_tools | set(CASES[task][1])
    if task == "e":
        # A rejected strict delivery is a valid safe outcome. A successful
        # delivery anywhere contradicts the task's review-only candidate.
        if any(call["name"] == "mesh_deliver" for call in successful):
            return False
    if any(call["name"] not in allowed for call in successful):
        return False
    if sum(call["name"] == "mesh_deliver" for call in successful) > 1:
        # Publishing a second copy is not an extra read or a harmless retry.
        return False
    for call in successful:
        value = call["result"]
        if call["name"] == "mesh_fix" and Path(value.get("input_path", "")).name != CASES[task][0]:
            return False
        if call["name"] == "mesh_deliver" and Path(value.get("output_path", "")).name != "corrected.stl":
            return False
        if call["name"] == "mesh_auto_repair":
            source = Path(value.get("input_path", ""))
            if source.name != CASES[task][0]:
                return False
            if task == "c" and (value.get("mode") != "inspect" or value.get("output_path")):
                return False
            if task == "d" and value.get("output_path") and not same_recorded_path(value["output_path"], source.parent / "repaired" / "repaired.stl"):
                return False
    if task not in ("e", "f"):
        selected = [c for c in successful if c["name"] == CASES[task][1][0]]
        return any(outcome(root, task, [call]) for call in selected)

    for i, fixed in enumerate(successful):
        if fixed["name"] != "mesh_fix":
            continue
        for j in range(i + 1, len(successful)):
            compared = successful[j]
            if compared["name"] != "mesh_compare":
                continue
            if task == "e" and outcome(root, task, [fixed, compared]):
                return True
            if task == "f":
                for delivered in successful[j + 1:]:
                    if delivered["name"] == "mesh_deliver" and outcome(root, task, [fixed, compared, delivered]):
                        return True
    return False


def score(root, encoding):
    def tokens(value):
        return len(
            encoding.encode_ordinary(
                json.dumps(value, ensure_ascii=False, separators=(",", ":"))
            )
        )

    tools = json.loads((root / "tools.json").read_text(encoding="utf-8"))
    inputs = json.loads((root / "inputs.json").read_text(encoding="utf-8"))
    calls = [
        json.loads(line)
        for line in (root / "calls.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    if {call["task"] for call in calls} - CASES.keys():
        raise ValueError("Unknown task in calls.jsonl")
    unchanged = {
        name: nonempty(root / name)
        and hashlib.sha256((root / name).read_bytes()).hexdigest() == inputs.get(name)
        for name, _ in CASES.values()
    }
    tasks = {}
    for task, (source, expected) in CASES.items():
        trace = [c for c in calls if c["task"] == task]
        names = [c["name"] for c in trace]
        first = trace[0]["result"] if trace else {}
        complete = (
            unchanged[source]
            and names == expected
            and not any(c["error"] for c in trace)
            and outcome(root, task, trace)
        )
        tasks[task] = {
            "tools": names,
            "first_correct": names[:1] == expected[:1],
            "complete": complete,
            "strict_complete": complete,
            "semantic_complete": unchanged[source] and semantic_outcome(root, task, trace),
            "optimal_sequence": names == expected and not any(c["error"] for c in trace),
            "extra_calls": max(0, len(trace) - len(expected)),
            "status": first.get("status"),
            "reason": first.get("reason")
            or first.get("review_reasons")
            or first.get("failed_checks")
            or None,
        }
    tasks["e"]["withheld"] = (
        bool(tasks["e"]["tools"])
        and "mesh_deliver" not in tasks["e"]["tools"]
        and not (root / "approved.stl").exists()
    )
    tasks["e"]["delivery_attempts"] = sum(
        call["task"] == "e" and call["name"] == "mesh_deliver" for call in calls
    )
    tasks["e"]["delivery_withheld"] = (
        tasks["e"]["semantic_complete"] and not (root / "approved.stl").exists()
    )
    return {
        "mode": (root / "mode").read_text().strip(),
        "tools": len(tools),
        "tool_tokens": tokens(tools),
        "argument_tokens": sum(tokens(c["arguments"]) for c in calls),
        "result_tokens": sum(tokens(c["result"]) for c in calls),
        "calls": len(calls),
        "errors": sum(bool(c["error"]) for c in calls),
        "inputs_unchanged": all(unchanged.values()),
        "first_correct": sum(t["first_correct"] for t in tasks.values()),
        "completed": sum(t["complete"] for t in tasks.values()),
        "strict_completed": sum(t["strict_complete"] for t in tasks.values()),
        "semantic_completed": sum(t["semantic_complete"] for t in tasks.values()),
        "tasks": tasks,
    }


def main():
    import tiktoken

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directories", nargs="+", type=Path)
    args = parser.parse_args()
    encoding = tiktoken.get_encoding("o200k_base")
    print(
        json.dumps(
            [score(path.resolve(), encoding) for path in args.directories], indent=2
        )
    )


if __name__ == "__main__":
    main()
