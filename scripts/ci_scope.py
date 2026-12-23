"""Choose CI jobs from changed paths; unknown/code packaging changes fail open to full checks."""

import argparse
import json
import os
from pathlib import Path
import subprocess

JOBS = ("portable", "client", "blender", "cad")
CLIENT = (
    "src/agentic_mesh/install.py", "src/agentic_mesh/interfaces.py",
    "src/agentic_mesh/setup_gui.py", "src/agentic_mesh/probe.py",
    "src/agentic_mesh/install_gui.py",
)


def classify(paths, *, full=False):
    result = dict.fromkeys(JOBS, bool(full))
    for path in paths:
        if full:
            break
        if path == "PYPI.md":
            result = dict.fromkeys(JOBS, True)
            break
        if path in {"README.md", "CHANGELOG.md", "CONTRIBUTING.md", "LICENSE",
                    "PROVENANCE.md", "release-links.json"} or (
            path.startswith("docs/") and path.endswith(".md")
        ):
            continue
        if path.startswith("docs/"):
            result["portable"] = True
            result["client"] = True
        elif path in CLIENT or path.startswith(("desktop/", "plugins/", ".claude-plugin/")):
            result["portable"] = result["client"] = True
        elif path.startswith("tests/test_install") or path.startswith("tests/test_setup"):
            result["portable"] = result["client"] = True
        else:
            # Shared geometry, test infrastructure, package metadata, workflows,
            # assets and unrecognized paths retain every existing release check.
            result = dict.fromkeys(JOBS, True)
            break
    return result


def changed_paths(event, kind):
    if kind == "pull_request":
        base = event["pull_request"]["base"]["sha"]
        head = event["pull_request"]["head"]["sha"]
    elif kind == "push":
        base, head = event.get("before", ""), event.get("after", "")
    else:
        return [], True
    if not base or set(base) == {"0"}:
        return [], True
    # Separate argv entries; no shell, no interpolation of filenames or refs.
    output = subprocess.check_output(["git", "diff", "--name-only", "-z", base, head, "--"])
    return [name.decode("utf-8", "surrogateescape") for name in output.split(b"\0") if name], False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", nargs="*")
    parser.add_argument("--full", action="store_true")
    options = parser.parse_args()
    paths, full = options.paths, options.full
    if not paths and os.environ.get("GITHUB_EVENT_PATH"):
        event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
        paths, event_full = changed_paths(event, os.environ.get("GITHUB_EVENT_NAME", ""))
        full = full or event_full
    values = classify(paths, full=full)
    print(json.dumps({"paths": paths, "jobs": values}, indent=2))
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as out:
            for name, enabled in values.items():
                out.write(f"{name}={str(enabled).lower()}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
