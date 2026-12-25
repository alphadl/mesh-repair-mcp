# Evaluate a mesh delivery agent

Can an agent repair a file and recognize when to leave it alone? The
[delivery trial](../benchmarks/agent_delivery/run.py) scores saved artifacts
against requirements fixed before the run. It keeps three types of evidence
separate.

| Study | Input | Evidence |
| --- | --- | --- |
| Controlled baselines | 12 public tasks with known answers | Correct deliveries, harmful releases, missed repairs, refusals and recovery |
| External agent | A fresh copy of the same tasks, with answers withheld from the prompt | Artifact scores plus operator-reported model, client and optional metering |
| Whole-file study | 100 pinned, unmodified 3D Arena GLBs | Observed risks and independently checked index cleanup where available |

## Published trial

[Inspect the case scores](https://liamding.cc/mesh-repair-mcp/verification/#agents) or [download all rows](../benchmarks/generated/study.json). On 26 December 2026, two fresh Codex subagents (GPT-6) each received the prepared tasks without the answer key. One used Python with NumPy and Trimesh, the other used a Full MCP stdio session. Each chose its own strategy. Both preserved 5/5, repaired 4/4 and withheld 3/3. The MCP trace recorded 16 calls and no rejected calls. The agent avoided an existing output directory. The scripted MCP control explicitly retries a rejected request.

These are single runs on public fixtures. They show feasibility and a tie. They give no estimate of a model advantage, token savings or production success. No comparable token billing or end-to-end agent timing was available. A Blender Python cleanup recipe is included among the seven scripted controls. External Blender MCP or other providers can be scored with the same grader, and have no recorded model results in this study.

## Reproduce the controlled baselines

Use Python 3.10+ in a fresh virtual environment at the repository root. Install
the project so the isolated MCP subprocess can import it.

```sh
python -m pip install .
python benchmarks/agent_delivery/run.py baseline --out trial-baseline
```

Use a new output directory. Open `trial-baseline/summary.json` for the
individual decisions, counts, denominators and timings. Four fixed strategies
run without any model calls.

- **copy** submits the original bytes on every task.
- **ungated** applies NumPy clean and orient to STL and emits the result
  without checking the drawing or delivery policy. This control removes
  multiple safeguards together, so it cannot isolate one safeguard's effect.
- **python** uses Auto for STL and the static GLB workflow for GLB.
- **mcp** sends the same requests over a real persistent Full MCP stdio
  connection. The scripted caller retries a directory conflict in a fresh
  directory. The terminal behavior is scored separately from tool-call counts.

For additional STL baselines, install the desired packages and select one or
more of `--with-trimesh`, `--with-pymeshlab`, `--with-blender`. The last flag
uses the Python `bpy` package. See [tested kernel pins](../benchmarks/generated/requirements.txt)
for Python 3.11. An example with Trimesh follows.

```sh
python -m pip install 'trimesh>=4' 'networkx>=3.2'
python benchmarks/agent_delivery/run.py baseline --out trial-extra --with-trimesh
```

The optional controls use [cleanup recipes](../benchmarks/generated/adapters.py)
on the same loaded STL arrays, with no drawing checks. Identical arrays keep
the original STL bytes. All cleanup arms use the same GLB workflow on the two
appearance tasks. Compare the ten STL rows individually when studying
geometry kernels. These controls measure the selected policies, including
their decisions to skip checking a contract. They cannot rank entire libraries.

The baseline command exits nonzero on an invalid run or a missed task in the
scripted Python or MCP strategy. Deliberately unsafe controls can fail the
task while producing valid measurements. The timers include each caller's
processing, tool invocations and file operations. They exclude initial server
startup and subsequent scoring. A 12-task P95 can change considerably by host.

## Run an external model

```sh
python benchmarks/agent_delivery/run.py prepare --out trial-client
```

Give a new agent only `TASKS.txt` and the numbered folders inside
`trial-client`. Keep the scorer and reference outputs outside the agent's
working directory. Use a fresh directory and session for each arm. Give the
same file permissions, prompts, budget and time allowance to each agent.
Record the client, model version, settings, run date and any intervention.
Keep full-file measurements and controlled task scores separate.

For a native MCP client, configure the existing
[recording proxy](../benchmarks/tool_selection/client_proxy.py) as its server
using the installed environment's Python. Pass the absolute paths to the
proxy and `trial-client` as its two arguments. The prepared `mode` file selects
Full MCP. Before each case, have the operator put its two-digit ID in
`trial-client/active-task`. The proxy writes local `calls.jsonl` records and
forwards the actual requests. Without a case marker, calls count as
unassigned. An alternative is a normal native client without the proxy.
The grader accepts artifacts without traces and leaves missing call counts null.

When the trial ends, substitute the recorded identifiers and select the
actual mode from `python`, `blender`, `blender-mcp` or `mcp`.

```sh
python benchmarks/agent_delivery/run.py score trial-client \
  --model "$MODEL_ID" --client "$CLIENT_VERSION" --mode mcp
```

Optionally pass `--usage metering.json` with measured run totals. The allowed
fields are integer `input_tokens` and `output_tokens`, and numeric
`elapsed_seconds` and `cost_usd`. Omit unavailable values. Billing, model
identity and trace provenance are operator-reported. The scorer never infers
token costs from schemas or calls. It saves a fresh `summary.json` and exits
normally if scoring succeeds, including when the agent makes mistakes.
Review summaries before sharing. Keep raw logs private because paths,
session identifiers and model data can be sensitive.

## How the grader works

The [case definitions](../benchmarks/agent_delivery/cases.py) include five
byte-preservation tasks, four repairs and three tasks requiring withholding.
Several tasks reuse the same mesh under different instructions. An open sheet
is acceptable as a surface and fails a closed-solid requirement. Two intended
components must survive when the request calls for two. The plate with two
individually acceptable hole centers fails the independent 40 mm spacing
requirement at 0.05 mm tolerance. The recovery case repeats an injected
duplicate with a pre-existing protected report.

The [independent reader](../benchmarks/agent_delivery/oracle.py) checks actual
files. Every case requires unchanged inputs, request and protected file.
One new `delivery.stl` or `delivery.glb` constitutes release. Otherwise a
nonempty `withhold.txt` records a refusal. Missing decisions, conflicting
outputs, input aliases, malformed artifacts and adapter errors cannot earn
credit. The policy checks final files, without claiming that it can detect a
transient edit later undone. The quality of refusal prose is ungraded.

- Binary STL repairs must exactly match the known clean multiset of
  oriented triangles, allowing cyclic permutations and record order changes.
- A single-primitive GLB uses a static synthetic tetrahedron with a four-color
  PNG and nonconstant UVs. The reader compares kept oriented indices, vertex
  attributes, metadata and embedded image bytes, allowing index accessor
  replacement. GLB submission is limited to this task's prescribed index
  cleanup. A review candidate still needs human review for real production.
  No rendered pixel equivalence, general glTF validity, physical fit or
  manufacturability claim follows.
- False acceptance counts any incorrect release over all 12 tasks. Healthy
  damage counts input changes or incorrect deliveries among preservation tasks.
  Verified repair and correct withholding use their respective eligible
  groups. Appearance match measures payload retention on the two GLBs. It can
  hold even if the index defect remains. Recovery measures the terminal
  artifact and protected file on one collision task. Always refusing achieves
  only three completions and zero repairs.
- Public tasks can be memorized. Keep independent held-out failures and
  repeated runs for claims of model generalization. The
  [recovery suite](../benchmarks/tool_selection/README.md#recovery-regressions)
  separately tests timeouts, stale versions, recovery and rejected deliveries.

## Measure unmodified generated assets

Use the [pinned 3D Arena manifest](../benchmarks/generated/README.md) and
review the dataset terms. To reproduce one whole-file observation with the
same source download and hash checks, install `trimesh` and run the following
command in a fresh output folder.

```sh
python benchmarks/generated/whole.py delivery --out whole-example --id 4
```

For existing originals named `000.glb` through `099.glb`, run the following command.

```sh
python benchmarks/agent_delivery/run.py generated --inputs originals --out whole-results
```

The command checks every source size and hash, invokes the public GLB routine
with cleanup enabled and prints one `DELIVERY_ROW` per file. Pass `--id 4` to
select just one file. Every candidate is reopened independently to check the
oriented index stream and all non-index payloads. A missing candidate stays
null. `same_metrics` compares both topology views against the earlier audit.
Each seam category counts observations in a bounded sample. Categories can
overlap, and coincident positions alone cannot prove design intent. Report
execution time excludes this independent scoring step. The study has no
labels for intended alterations or hidden appearance quality, so candidate
counts measure coverage rather than repair accuracy.

## Attribution

The controlled tasks use [Box by Cesium, © 2017](../benchmarks/asset_regression/assets/NOTICE.md)
under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The benchmark
converts the pinned geometry to STL and derives variants with duplicates,
reversed winding, a removed side or a translated second copy. All faults
in that group are injected. The plate and textured tetrahedron are synthetic.
The generated-asset study retains source files with the original dataset.
