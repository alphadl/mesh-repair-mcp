"""Exercise all CAD clients against the installed candidate wheel (Python 3.12)."""

from collections import Counter
from hashlib import sha256
from importlib.metadata import distribution
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import tomllib

import agentic_mesh


ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples/integrations/cad_acceptance"
EXPECTED = {
    "nominal": ("ready", "ready"),
    "reversed-face": ("failed", "ready"),
    "duplicate-face": ("failed", "ready"),
    "offset-bore": ("failed", "failed"),
    "missing-bore": ("failed", "failed"),
    "undersized-bore": ("failed", "failed"),
    "incomplete-check": ("needs_review", "needs_review"),
}
# Seven inputs plus three readbacks. Deliver also covers three overwrites,
# a stale version and two refusal attempts on each of four withheld cases.
CALLS = {"mesh_check": 10, "mesh_fix": 7, "mesh_compare": 1, "mesh_deliver": 15}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def check_wheel():
    with (ROOT / "pyproject.toml").open("rb") as stream:
        project = tomllib.load(stream)["project"]
    installed = distribution(project["name"])
    require(installed.version == project["version"] == agentic_mesh.__version__,
            "Installed CAD package version differs from the release candidate")
    wheel, = (ROOT / "dist").glob("*.whl")
    expected = digest(wheel)
    # pip records the local archive's digest on installation. A matching
    # version alone would allow an older build of the same version to pass.
    source = json.loads(installed.read_text("direct_url.json") or "{}")
    archive = source.get("archive_info", {})
    require(archive.get("hashes", {}).get("sha256") == expected
            or archive.get("hash") == f"sha256={expected}",
            "Install the candidate dist/*.whl with pip in a fresh environment")
    print("CAD wheel", wheel.name, expected, flush=True)
    return installed.version


def check_run(folder, client, version):
    report = json.loads((folder / "report.json").read_text(encoding="utf-8"))
    require(report["adapter"] == client and report["result"] == "passed",
            f"{client} did not pass")
    require(report["versions"]["mesh-repair-mcp"] == version,
            f"{client} used a different package version")
    with (folder / "calls.jsonl").open(encoding="utf-8") as stream:
        calls = Counter(json.loads(line)["tool"] for line in stream)
    require(calls == CALLS and report["tool_calls"] == sum(CALLS.values()),
            f"{client} unexpected tool counts {calls}")

    cases = report["cases"]
    verdicts = {r["name"]: (r["check"]["status"], r["fixed"]["status"]) for r in cases}
    require(len(cases) == len(EXPECTED) and verdicts == EXPECTED,
            f"{client} unexpected verdicts {verdicts}")
    protected = ["contract.json", "limited-contract.json"]
    protected.extend(f"inputs/{name}.stl" for name in EXPECTED)
    originals = {name: digest(folder / name) for name in protected}
    require(originals == report["protected_file_sha256"],
            f"{client} input or contract hash mismatch")
    outputs = {p.name: digest(p) for p in (folder / "delivered").iterdir()}
    ready = {f"{name}.stl" for name, (_, status) in EXPECTED.items() if status == "ready"}
    require(set(outputs) == ready, f"{client} unexpected output files {sorted(outputs)}")
    for case in cases:
        name = case["name"]
        filename = f"{name}.stl"
        require(case["delivered"] is (filename in ready),
                f"{client} incorrect delivery decision for {name}")
        if case["delivered"]:
            require(case["output_sha256"] == outputs[filename],
                    f"{client} delivered bytes changed for {name}")
    print(client, report["versions"], report["tool_calls"], "calls", outputs, flush=True)
    return originals, outputs


def main():
    version = check_wheel()
    python = [sys.executable, "-I"]
    subprocess.run(
        [*python, "-m", "unittest", "discover", "-s", str(EXAMPLE),
         "-p", "test_delivery_gate.py", "-v"],
        check=True,
    )
    with TemporaryDirectory(prefix="cad-clients-") as temp:
        clients = ("mcp", "smolagents", "adk")
        failed = []
        for client in clients:
            trial = subprocess.run(
                [*python, str(EXAMPLE / "cad_acceptance_demo.py"),
                 "--adapter", client, "--out", str(Path(temp) / client)],
                check=False,
            )
            if trial.returncode:
                failed.append(client)
        require(not failed, f"CAD client trials failed {failed}")
        reference = None
        for client in clients:
            observed = check_run(Path(temp) / client, client, version)
            if reference is not None:
                require(observed == reference, f"CAD files differ for {client}")
            reference = observed


if __name__ == "__main__":
    main()
