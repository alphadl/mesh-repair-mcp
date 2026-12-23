"""Require the full successful matrix on this exact SHA before publication."""

import json
import os
import subprocess

REQUIRED = {
    "changes", "verified", "client-setup", "blender", "cad-exports",
    *(f"portable ({system}, {python})" for system in ("ubuntu-latest", "macos-latest")
      for python in ("3.10", "3.12")),
    *(f"build123d-pin-fit ({version})" for version in ("0.10.0", "0.11.1", "0.15.0")),
}


def complete(jobs):
    by_name = {job["name"]: job for job in jobs}
    return all(name in by_name and by_name[name].get("conclusion") == "success"
               for name in REQUIRED)


def gh(*args):
    return json.loads(subprocess.check_output(["gh", *args], text=True))


def main():
    repo, sha = os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_SHA"]
    runs = gh("run", "list", "--repo", repo, "--commit", sha,
              "--workflow", "test.yml", "--status", "success", "--limit", "30",
              "--json", "databaseId,headSha,event")
    for run in runs:
        if run["headSha"] != sha or run["event"] not in {"push", "workflow_dispatch"}:
            continue
        details = gh("run", "view", str(run["databaseId"]), "--repo", repo, "--json", "jobs")
        if complete(details["jobs"]):
            print(f"Full exact-commit CI verified: {run['databaseId']}")
            return 0
    raise SystemExit(
        "No successful full matrix on this exact SHA. Run Verify Mesh Repair MCP "
        "manually on main and wait for every job; docs-only success is insufficient."
    )


if __name__ == "__main__":
    raise SystemExit(main())
