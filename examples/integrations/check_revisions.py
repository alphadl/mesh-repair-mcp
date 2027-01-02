"""Check several local STL revisions against one drawing contract, read-only."""

import argparse
import json
from pathlib import Path
import sys

from mesh_repair_advanced.acceptance import freeze_contract
from mesh_repair_advanced.cad import mesh_check
from mesh_repair_advanced.models import RepairPolicy


class _DuplicateKeyError(ValueError):
    pass


def _unique_keys(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise _DuplicateKeyError("duplicate contract key")
        obj[key] = value
    return obj


def load_contract(path):
    """Read and validate a JSON drawing contract before checking any STL files."""
    try:
        raw = Path(path).read_text(encoding="utf-8-sig")
        data = json.loads(raw, object_pairs_hook=_unique_keys)
    except _DuplicateKeyError as exc:
        raise ValueError("duplicate contract key") from exc
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("unreadable contract") from exc
    if not isinstance(data, dict):
        raise ValueError("contract must be a JSON object")
    try:
        freeze_contract(data, RepairPolicy.for_profile("solid"))
    except Exception as exc:
        raise ValueError("invalid contract") from exc
    return data


def check_revisions(contract, paths):
    """Return one sanitized verdict record per input in argument order."""
    rows = []
    for ordinal, path in enumerate(paths, start=1):
        try:
            result = mesh_check(path, acceptance=contract)
        except Exception:
            rows.append(
                {
                    "ordinal": ordinal,
                    "verdict": "error",
                    "failed_checks": [],
                    "unknown_checks": [],
                }
            )
            continue
        rows.append(
            {
                "ordinal": ordinal,
                "verdict": str(result.get("status", "error")),
                "failed_checks": list(result.get("failed_checks", [])),
                "unknown_checks": list(result.get("unknown_checks", [])),
            }
        )
    return rows


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--contract",
        required=True,
        help="Path to the JSON drawing contract.",
    )
    parser.add_argument(
        "inputs",
        nargs="+",
        help="One or more local STL revision paths to check in order.",
    )
    args = parser.parse_args(argv)
    try:
        contract = load_contract(args.contract)
    except ValueError as exc:
        print(f"Contract error: {exc}.", file=sys.stderr)
        return 2
    rows = check_revisions(contract, args.inputs)
    for row in rows:
        print(json.dumps(row))
    return 0 if all(row["verdict"] == "ready" for row in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
