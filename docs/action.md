# Review an STL in GitHub Actions

After your CAD export step, check the exact STL the next tool will read.
The action leaves the input untouched. The job summary compares the drawing
and measurements, then gives a next step. A failed or inconclusive check
blocks delivery.

## Try the action

This example uses a local checkout of this revision of Mesh Repair MCP.
It generates a **synthetic** plate. Change `nominal.stl` to `offset.stl`
to exercise the failure path. The sample offset is 0.50 model units.
For another repository, replace `uses: ./` on the check with
`uses: alphadl/mesh-repair-mcp@FULL_COMMIT_SHA`, using a reviewed commit
that includes the report action. Replace the sample generator with your
export step and use your own drawing and STL paths.

```yaml
name: Inspect an exported plate
on: [workflow_dispatch]
permissions:
  contents: read
jobs:
  verify:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1
        with:
          persist-credentials: false
      - uses: actions/setup-python@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0
        with:
          python-version: '3.12'
      - name: Generate demonstration STLs
        run: |
          python -m pip install mesh-repair-mcp==0.10.0
          mesh-repair cad-demo --generate-only --out plate-demo
      - name: Check the plate
        uses: ./
        id: plate
        with:
          stl: plate-demo/nominal.stl
          contract: plate-demo/plate.json
          preview: 'true'  # Embed this public example's geometry in the artifact.
      - name: Read the report even if the check failed
        if: ${{ !cancelled() && steps.plate.outputs.report-path != '' }}
        env:
          REPORT: ${{ steps.plate.outputs.report-path }}
        run: jq '{status, failed_checks, unknown_checks}' "$REPORT"
```

Use a Linux runner with Bash and Python 3.10+ with `venv` and pip.
Each check installs the PyPI release `mesh-repair-mcp==0.10.0` into an
isolated temporary environment. The example installs it separately for
the fixture generator. A normal consumer needs only the check step after
checkout, Python setup and export. No PR comment or write permission is needed.

## Read the result

For example, move each center outward by 0.04 on a plate with holes at
(−20, 0) and (20, 0). Both center errors are below 0.05. The pitch is
over the 40.05 upper limit. An abridged summary, rounded for readability,
would show the following.

| Check | Requirement | Measured | Δ from target | Result |
| --- | --- | --- | --- | --- |
| Hole spacing | 40 ± 0.05 | 40.08 | +0.08 | fail |
| Hole 1 · XY center | (−20, 0) ± 0.05 | (−20.04, 0) | 0.04 | pass |
| Hole 2 · XY center | (20, 0) ± 0.05 | (20.04, 0) | 0.04 | pass |

Correct the pitch in CAD and re-export. The gate uses the unrounded checker
result. Center error is the XY distance to the requested center. Other
numerical deviations are measured minus target. Pin gap means the minimum
radial clearance along the specified insertion axis. Fitted diameter alone
can hide interference with the polygonal wall. See the
[pin example](../examples/build123d/) and [measurement limits](cad.md).
STLs have no units. Keep drawing and model coordinates in the same units.

| Input | Default | Behavior |
| --- | --- | --- |
| `stl` | Required | File to inspect in the runner workspace |
| `contract` | Empty | Path to a [JSON drawing](../examples/cad/plate.json). Omit for a basic solid check without drawing tolerances. |
| `upload` | `'true'` | Upload a separate `mesh-report-*` artifact for each invocation with seven-day retention. |
| `preview` | `'false'` | Include an offline 3D view when possible. Only enable if the model may be shared. |

The action writes `report.json` and `report.html` to a unique directory in
the runner's temporary space. It uploads the directory before enforcing the
verdict. Download the artifact from the run summary, extract it, and open
`report.html`. A requested preview adds `preview.html` for supported single-solid
STLs up to 4 MiB and 32,000 triangles that match the checked fingerprint.
A missing or unsupported preview cannot turn a failed check into a pass.

**Privacy.** The optional preview contains recoverable geometry. Even the
default reports can reveal paths, measurements, tolerances and errors.
Set `upload: 'false'` to keep report files on the runner only. Job logs
and the summary still expose the JSON result and measurements. Review who can
read the workflow run before checking sensitive designs.

| Output | Value |
| --- | --- |
| `verdict` | `ready`, `failed`, `error` or `needs_review` |
| `exit-code` | `0`, `1`, `2` or `3`, respectively. Only 0 passes. |
| `report-path` | Absolute runner path to the JSON result |
| `report-dir` | Absolute runner directory for the report files |
| `artifact-url` | GitHub artifact link after successful upload, otherwise empty |

A runner setup or dependency failure can stop the action before a checker
result exists. An upload failure can fail the job even with a ready model.
Use the job outcome as your delivery gate. Run only reviewed action code
and export scripts on untrusted contributions.
