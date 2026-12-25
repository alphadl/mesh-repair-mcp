# Evaluate a mesh delivery agent

Can an agent repair a file and recognize when to leave it alone? The
[delivery trial](../benchmarks/agent_delivery/run.py) scores saved artifacts
against requirements fixed before the run. It keeps three types of evidence
separate.

| Study | Input | Evidence |
| --- | --- | --- |
| Controlled baselines | 12 public tasks with known answers | Correct deliveries, harmful releases, missed repairs, refusals and recovery |
| External agent | Parameterized variants with one workspace and one model context per task | Artifact scores plus operator-reported model, client and optional metering |
| Whole-file study | 100 pinned, unmodified 3D Arena GLBs | Observed risks and independently checked index cleanup where available |

## Published trial

[Inspect the case scores](https://liamding.cc/mesh-repair-mcp/verification/#agents) or [download all rows](../benchmarks/generated/study.json). On 26 December 2026, two fresh Codex subagents (GPT-6) each received the same twelve public inputs in a shared-directory layout. One used Python with NumPy and Trimesh, the other used a Full MCP stdio session. Each chose its own strategy. Both preserved 5/5, repaired 4/4 and withheld 3/3. The MCP trace recorded 16 calls and no rejected calls. The agent avoided an existing output directory. The scripted MCP control explicitly retries a rejected request.

**These scores describe the public regression only.** In the shared workspace,
input 01 was the answer to repairs 03, 07 and 12. Input 04 was the answer
to 10. Copying these two files across folders earns all four repair credits
without performing a repair. This establishes a shortcut. It does not show
that either agent used it. No isolated model trial is reported here.
The historical runs each cover one set of public fixtures. They give no estimate of a model advantage, token savings or production success. No comparable token billing or end-to-end agent timing was available. A Blender Python cleanup recipe is included among the seven scripted controls. External Blender MCP or other providers can be scored with the same grader, and have no recorded model results in this study.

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

Use the same installed environment as for the controls. Run these commands
on the operator's host. Keep `host` private. It contains the generation seed,
trial identifier and later the scored decisions. The default protocol,
`isolated-variants-v1`, randomizes the order and varies individual box and
tetrahedron dimensions, damaged faces and plate spacing. The
[generator](../benchmarks/agent_delivery/holdout.py) rejects any repair
answer that the grader would accept by copying a visible input, even with a
different STL header or a relocated GLB index buffer.

```sh
python benchmarks/agent_delivery/run.py prepare --out host
python benchmarks/agent_delivery/run.py stage host --task 01 --out work-01
```

Start a **fresh worker and model conversation for each task**. Expose only
`work-01` as the worker's data directory and ask the model to follow
`TASK.txt`. Provide the installed tools and a fresh MCP session if needed.
Deny access to the checkout, scorer, host, other cases, past conversations,
shared scratch space and external data sources. The operator provides process
and filesystem isolation. The CLI stages files and checks them after the run.
It cannot enforce sandbox boundaries or erase client memory.

Stop the worker before collecting its result. The operator uses the following command.

```sh
python benchmarks/agent_delivery/run.py collect host --task 01 --from work-01
```

Repeat stage, run and collect for 02 through 12 with new directories.
Use `collect ... --failed` for a timeout or execution failure, even if the
worker left output. The task counts as invalid. The host allows one active
task at a time and scores only complete trials. Keep each directory for
audit. To compare another arm on the **same** variants, start with
`prepare --match host --out host-b` and stage into new directories. Match
the trial IDs, prompts, permissions and budgets. Record settings, date
and interventions. Use independent seeds for repeat trials. The generator
and task families are public, so repeated success alone cannot demonstrate
generalization to unseen asset families.

For native MCP call counts, run a fresh
[recording proxy](../benchmarks/tool_selection/client_proxy.py) in each
worker with the installed environment's Python. Provision the script on its
own. Pass its absolute path and the worker's staged directory as arguments.
The staged `mode` selects Full MCP and `active-task` assigns the case ID.
The proxy writes local `calls.jsonl`. The grader also accepts artifacts
without traces and leaves unavailable counts null.

After collecting all twelve decisions, substitute the recorded identifiers
and select the actual mode from `python`, `blender`, `blender-mcp` or `mcp`.

```sh
python benchmarks/agent_delivery/run.py score host \
  --model "$MODEL_ID" --client "$CLIENT_VERSION" --mode mcp
```

For legacy scripts only, use `--public-regression` on **both** `prepare`
and `score`. This recreates `TASKS.txt` with twelve numbered folders and
labels new summaries `public-regression-v1`. The scripted `baseline`
command still uses these fixtures. Report the two protocols separately.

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
In the public regression, several tasks reuse the same mesh under different instructions. An open sheet
is acceptable as a surface and fails a closed-solid requirement. Two intended
components must survive when the request calls for two. The public plate with two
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

The controlled tasks and isolated variants use [Box by Cesium, © 2017](../benchmarks/asset_regression/assets/NOTICE.md)
under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The benchmark
converts the pinned geometry to STL and derives variants with scaling, duplicates,
reversed winding, a removed side or a translated second copy. All faults
in that group are injected. The plate and textured tetrahedron are synthetic.
The generated-asset study retains source files with the original dataset.
