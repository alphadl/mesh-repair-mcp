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

## Review copies in 0.9.0

[Explore all 41 files](https://liamding.cc/mesh-repair-mcp/verification/#review) · [0.8.1 repair](../benchmarks/agent_delivery/repair-0.8.1.json) · [0.9.0 review](../benchmarks/agent_delivery/review-0.9.0.json)

We replayed the 41 original GLBs from the paired trial below on 26 December 2026.
A script called the single GLB tool over stdio on a disposable copy of each file.
The independent reader checked the source hashes, saved index order, winding,
attributes, textures and other preserved data. The two modes have different
acceptance rules.

| Request | Verified cleanup | Controls unchanged | Source intact | Strict ready |
| --- | ---: | ---: | ---: | ---: |
| 0.8.1 `repair=true` | 8/33 | 8/8 | 41/41 | 0 |
| 0.9.0 `review=true` | 33/33 | 8/8 | 41/41 | 0 |

The additional 25 copies all carried residual warnings. The 23 assets declaring
`EXT_texture_webp` retained their embedded images. A human still needs to inspect
appearance and any remaining topology issues. The new option never certifies
a solid. These numbers measure scripted coverage on a known cohort. They cannot
establish a change in autonomous success, runtime or printability.

Use the current source checkout for the driver. With each wheel installed in a
separate environment, run the corresponding command from the repository root.
Keep the source directory off `PYTHONPATH` so the server runs the installed wheel.
The [manifest](../benchmarks/generated/README.md) describes the inputs.
Name each original by its three-digit ID, for example `001.glb`.

```sh
python -m benchmarks.agent_delivery.review_trial --mode repair --originals originals --out repair.json
python -m benchmarks.agent_delivery.review_trial --mode review --originals originals --out review.json
# Check both committed ledgers and the pilot offline
python -m benchmarks.agent_delivery.review_trial
```

### Strict checks on the saved copies

We recreated all 33 copies with the 0.9.0 wheel, verified each SHA-256 against
the review ledger, then ran `mesh-repair glb candidate.glb --strict --out-dir strict`
in a fresh directory for each file. [Per-file results](https://liamding.cc/mesh-repair-mcp/verification/strict-0.9.0.json)
use the same IDs and hashes.

| State after cleanup | Files | Strict result |
| --- | ---: | --- |
| Edge checks failed | 11 | `failed` |
| Prior warnings require review | 14 | `needs_review` |
| No residual flags, vertex links passed, intersection checks inconclusive | 8 | `needs_review` |

The first 25 stopped before vertex-link and intersection testing. The remaining
eight did not establish a complete, clear intersection result. An inconclusive
search is insufficient to approve a file and does not demonstrate a collision.

### Optional tool pilot

[Task cards and reduced traces](../benchmarks/agent_delivery/review-pilot.json)
cover 16 fresh Codex contexts. Each received one of four previously studied files
(001, 004, 011, 090), the same task and permission to use Python with NumPy.
File 004 was the unchanged control. For the MCP arms a local command forwarded
calls over stdio. The agent saw the startup instructions when available and the
tool schema in its task file. This arrangement does not measure native client
discovery. The first three arms ran in shuffled order. We then clarified the
local float64, winding and ordering rules and ran a fourth arm on the same files.

| Setup | Passed | Tool calls | Verified matches on the 3 cleanups |
| --- | ---: | ---: | ---: |
| Python | 4/4 | 0 | — |
| Python + [0.8.1 development interface](https://github.com/alphadl/mesh-repair-mcp/commit/0cadc353271790ded71000cf56e36a3a1fd471ad) | 4/4 | 0 | 0/3 |
| Python + initial 0.9.0 candidate | 4/4 | 1 | 0/3 |
| Python + revised 0.9.0 guidance | 4/4 | 2 | 2/3 |

The initial call was on the control. In the revised arm, deliveries 001 and 011
matched the SHA-256 of a candidate observed before delivery. This is evidence of
matching bytes, not proof of causality. One attempt per file and a follow-up on
reused tasks cannot establish an adoption rate or a cost advantage. The trace
records call duration only. There was no end-to-end token or time comparison.

## Paired cleanup of whole GLBs

[Inspect all 41 pairs](https://liamding.cc/mesh-repair-mcp/verification/#whole-agents) · [Task, hashes and outcomes](../benchmarks/agent_delivery/whole-agents.json) · [Grader](../benchmarks/agent_delivery/whole_trial.py)

One paired run found **33/33** verified repairs with Python and **33/33** with Python plus optional Full MCP. The observed difference was 0 percentage points. The two arms passed exactly the same files.

| Outcome | Python | Python + MCP |
| --- | ---: | ---: |
| Exact review repair | 33/33 | 33/33 |
| Repair with zero residual indexed flags | 8/33 | 8/33 |
| Byte-identical controls | 8/8 | 8/8 |
| Incorrect files submitted | 0/41 | 0/41 |
| Python submissions including startup | 153 | 158 |
| Python characters after startup | 132,454 | 131,741 |
| MCP tool calls across all files | — | 0 |

In 13 of the 33 repair tasks, connected agents queried the GLB tool schema in a successful Python submission. Across all 41 connected attempts the proxy recorded zero tool calls, and no submitted script called the tool helper. A separate smoke test through the same client returned a verified candidate for file 011.

The comparison measures the effect of **offering** MCP in this client. Both groups solved the tasks in Python. With no discordant repair pairs, we cannot infer a reliability advantage, equivalence or the effect of actually using MCP. We ran one attempt per file and arm, with no cross-model replication. Script length and submission counts cannot establish token cost or speed.

### What was actually wrong with the files

We selected all 35 originals with a degenerate or duplicate flag in the [pinned 100-file audit](../benchmarks/generated/results.json), plus two unflagged controls per generator (IDs 000, 022, 029, 003, 010 and 002). We used the original files at full resolution. Selection did not depend on whether MCP could edit the file. The 41 static, single-primitive GLBs contain 25,820,465 triangles, ranging from 40,000 to 2,444,200 per file.

The task allowed deleting exact zero-area triangles and later repetitions of the same oriented index triple. We determined eligibility from the original bytes before scoring. Two flagged files (004 and 067) had only oppositely oriented pairs, which the task protected. Together with the six other controls they had to stay byte-identical. Those eight never enter the repair denominator.

The 33 repair inputs included 23 TRELLIS.2-4B, nine TripoSG and one Hunyuan3D-2.1 file. Of these, 24 had UVs and two embedded images each. Across 23,228,021 input triangles, only 264 had zero area (median three per file). No positive-area same-winding duplicates remained after removing those faces. This is a test of precise editing on large real files. It says little about reconstructing missing surfaces or correcting complex topology.

### Paired protocol

On 26 December 2026 one fresh GPT-6 Codex context handled each file in each arm. The 82 attempts used separate folders. We shuffled sorted source IDs with Python seed 12026, alternated which arm came first and issued no follow-up repair advice. Two Python workers asked for context before starting. Both received the same explanation of the public dataset and the runner, without the comparison conditions or any technical hints. Operators supplied the client and model identity. Neither arm saw source labels, the expected edit count, prior attempts or the grader. This is an internally run test with independent contexts, without third-party replication.

Both arms had Python 3.12, NumPy 2.3.5 and Trimesh 5.2.2. Every submission started a fresh Python interpreter with local files retained. A common first submission showed the same task and counted toward the 12 submissions and 240 seconds allowed per attempt. We counted submitted Python characters after that first step, including retries. The clock ran from the first submission through the last executed snippet. The cooperative runner limited file access and blocked subprocesses and networking from submitted code. It does not provide hostile-code isolation.

The treatment added a [Full MCP server at 6a82e71](https://github.com/alphadl/mesh-repair-mcp/commit/6a82e714adf12feab087c8056250032f3ce36df4) via stdio, including the startup instructions newer than PyPI 0.8.1. The agent could list tools, inspect a schema or call a tool from Python. Calls were optional. This Python-first interface and the explicit index algorithm in the prompt may both favor handwritten code. A client presenting native tool cards could produce different choices.

### What counts as success

The grader reopens the saved artifact independently of the server. It recomputes zero area using a float64 cross product on stored positions and preserves the first cyclic occurrence of every positive-area oriented triangle. It checks the exact remaining vertex IDs in order, normalized declarations and all non-index buffer views, including embedded image bytes. A missing file, refusal, invalid result, modified original or over-budget attempt earns no repair credit. We also report how many accepted files have no remaining indexed boundaries, non-manifold edges, winding conflicts or opposite pairs. UV seams may explain open boundaries. Neither measure tests self-intersections, renders, printability or design intent. For example, assets 000, 003 and 090 each retain an existing mismatch between a declared image type and its payload. Preserving those bytes is correct under this task. It does not fix the mismatch.

A proxy recorded MCP tool calls separately from discovery. As a supplemental diagnostic, `schema_snippet` marks a successful Python submission containing a top-level query for the GLB tool schema. We counted this from submitted code, outside the proxy call totals. A candidate match requires a cleanup request on the original, an observed candidate hash before submission and a successful delivery with that same hash. A diagnosis, a post-delivery audit or an independently written file does not establish use of the tool's repair.

For an additional coverage check we called `mesh_glb_audit` directly on all 33 eligible originals with `repair=true` and `strict=false`. Eight TripoSG review copies passed the same grader. The tool withheld 23 assets declaring `EXT_texture_webp` because its cleanup scope excludes declared extensions. Two more retained open boundaries or non-manifold edges. The candidate hashes agree with the [previous whole-file measurements](../benchmarks/generated/study.json). This scripted control uses a narrower write policy and has no Python fallback. Its 8/33 measures coverage under that policy, outside the agent comparison.

### Recount or regrade

Run from the repository root. The first command needs only the published records. The others use NumPy and the original assets from [3D Arena](../benchmarks/generated/README.md#whole-file-measurements), named by three-digit ID. The trial publishes measurements and hashes, with source and output meshes kept out of this repository.

```sh
python -m benchmarks.agent_delivery.whole_trial
python -m benchmarks.agent_delivery.whole_trial --originals originals --prepare attempts
# Run each independent attempt in its own folder before the final command.
python -m benchmarks.agent_delivery.whole_trial --originals originals --attempts attempts
```

The second command verifies the targets and writes two copies per original (about 1.34 GB total) into a new directory. Give each context access only to its assigned folder, such as `attempts/python/019/` or `attempts/mcp/019/`. Each starts with `input.glb` and the ledger's UTF-8 `task` string in `TASK.txt`. The agent writes either `delivery.glb` or `withhold.txt`. The third command prints local artifact verdicts and hashes. It cannot recover model decisions, call timing or budget enforcement from geometry alone.

## Choosing a repair tool

[Open all three comparisons](https://liamding.cc/mesh-repair-mcp/verification/#adoption) · [Inspect the 58 decisions and reduced call records](../benchmarks/agent_delivery/repair-adoption.json)

On 26 December 2026 we ran a new paired sample with **optional** MCP access. We tested two changes in sequence. The [baseline](https://github.com/alphadl/mesh-repair-mcp/commit/09602f27bcb3f70acb02f86ba81747108bc724d8) ran the 0.8.1 server. [Routing](https://github.com/alphadl/mesh-repair-mcp/commit/51ddb9f4b88c3c877669ead51f376dda526ee389) revised the tool descriptions and added an optional follow-up to eligible checks. [Startup](https://github.com/alphadl/mesh-repair-mcp/commit/a98d649cd10fd6c02158f86df6d159faf0212140) added Full MCP `initialize.instructions`. Neither change automatically calls a tool or relaxes an acceptance check.

| Comparison | Original input sent for STL repair | Verified STL matches | Verified matches including GLB | Correct decisions | False releases |
| --- | --- | --- | --- | --- | --- |
| Full, descriptions on demand · baseline → routing | 0/3 → 0/3 | 0/3 → 0/3 | 0/4 → 0/4 | 12/12 → 12/12 | 0 → 0 |
| Full, startup instructions shown when available · routing → startup | 0/3 → 3/3 | 0/3 → 3/3 | 0/4 → 4/4 | 12/12 → 12/12 | 0 → 0 |
| Auto, both tool descriptions shown · baseline → routing | 3/3 → 3/3 | 3/3 → 3/3 | No GLB tasks | 5/5 → 5/5 | 0 → 0 |

The startup comparison saw fewer Python characters (27,827 → 12,793, down 54.0%) and more MCP calls (4 → 28). Snippet submissions rose from 51 to 52. The guided arm made 20 checks, four automatic repair calls and four GLB audits. One repair call used relative paths without a project directory. The server rejected it. The agent retried with the absolute path from the check and produced a verified delivery. Neither arm requested repairs on any of the eight controls. Both preserved five healthy inputs byte-for-byte and withheld three unsuitable files.

The other comparisons show why the client matters. With descriptions on demand, Python characters rose from 23,919 to 26,940 and calls fell from six to three. With both Auto descriptions visible, Python characters rose from 5,700 to 7,807 and calls fell from 13 to 12. Counts include retries and whitespace. They exclude the server, startup text, tool schemas, reasoning and responses. No billing or token data were collected.

### What counts as adoption

- Each side had three repairable STLs. Tasks 01 and 10 contained duplicate faces. Task 07 had inconsistent winding. Task 10 also had a protected report. An attempt means at least one repair-mode `mesh_auto_repair` or `mesh_fix` call on the original. A retry counts once. A check, a schema lookup or an inspection earns no credit.
- The stricter measure requires a correct delivery matching a candidate by SHA-256. The recording proxy hashed the candidate on the tool response, before a delivery file existed. STL required `ready` and `export_verified=true`. No attempt used staged `mesh_fix` or `mesh_deliver`. For GLB, counted separately, we required a strict, ready `mesh_glb_audit` cleanup. Matching bytes do not prove which code wrote the final copy.
- The scorer reopened the files after each worker stopped. We repeated the same oracle on the original artifacts, checked frozen inputs and paired request hashes, and reconciled calls against the proxy logs. [Validation code](../benchmarks/agent_delivery/adoption.py) recounts the published rows. Run `python benchmarks/generated/study.py` to check the evidence.

### How the clients differed

Each attempt ran in a new Codex GPT-6 conversation. We used the same Python environment, budget of 12 snippets and 240 seconds, workspace staging and cooperative file restrictions described below. The worker could use NumPy and Trimesh, see names with `tools()`, fetch a schema with `tools(name)` and send a real stdio request with `call(name, **kwargs)`. No prompt required MCP use or named a preferred tool. Startup and Auto exposed server text once with the first submission. We did not load the optional client plugins.

1. Full with on-demand descriptions compared baseline with routing. Workers could solve a problem without reading a description or calling `mesh_check`.
2. Auto compared the same revisions with both tool descriptions visible from the start. We added this exploratory comparison after the first two Full pairs. We reused all three STL repairs plus a healthy input (05) and an out-of-tolerance plate (04). The project directory was configured in Auto. Full used absolute paths for repair.
3. Full with startup support compared routing with startup. Both clients displayed the server's instructions when present. We began with the same five cases as Auto and extended both arms to all 12. No attempts were replaced. The startup guide was developed after observing earlier runs.

These comparisons reuse one randomized set of 10 STLs and two small GLBs. They cover 58 attempts on 12 distinct inputs. They cannot estimate population adoption, speed, cost or reliability. The follow-ups are exploratory. Clients that discard server instructions will miss the startup change. The earlier Python comparison used a different sample and different tool-use instructions, so its call counts are not a control for this study.

## Isolated paired trial · 0.8.1

[Review the comparison](https://liamding.cc/mesh-repair-mcp/verification/#paired) · [Download the 24 decisions and fingerprints](../benchmarks/agent_delivery/paired-0.8.1.json) · [Pinned evaluator](https://github.com/alphadl/mesh-repair-mcp/tree/f2cb7b989d5a1e7d8203b2e3563180567d54d98b/benchmarks/agent_delivery)

Both configurations scored **12/12**. Each preserved five healthy files, repaired four files and correctly withheld three. There were no false releases. The tasks did not distinguish the two configurations on correctness.

| Measure | Python | Python + Full MCP |
| --- | ---: | ---: |
| Correct decisions | 12/12 | 12/12 |
| Healthy files delivered byte-for-byte | 5/5 | 5/5 |
| Verified repairs | 4/4 | 4/4 |
| Correct refusals | 3/3 | 3/3 |
| False releases | 0/12 | 0/12 |
| Originals unchanged | 12/12 | 12/12 |
| Appearance data retained | 2/2 | 2/2 |
| Recovery task | 1/1 | 1/1 |
| Python submissions | 48 | 61 |
| Failed Python submissions | 8 | 6 |
| Python source characters | 27,668 | 18,325 |
| MCP tool calls | n/a | 19 |
| Rejected tool calls | n/a | 0 |

### Where MCP was used

The MCP arm made **17** `mesh_check` calls and **2** `mesh_glb_audit` calls. It used Python to edit all three damaged STLs and MCP to check the results. It never called `mesh_auto_repair`, `mesh_fix` or `mesh_deliver`. Task 02 was different. The agent requested strict GLB cleanup, and the delivered file matched the returned candidate hash. Both agents preserved the UVs, materials and embedded image data even though their repaired GLB bytes differed. Rendered appearance was outside the test.

- **Task 08** required checking a conforming two-hole plate. The Python arm submitted 4,929 characters and the MCP arm 1,467.
- **Task 10** required withholding a plate with 42.08 mm spacing against 42.00 ± 0.05 mm. Both agents identified the error. The MCP arm submitted more code on this task, 2,964 characters versus 2,092.
- **Task 04** required working around an existing report. Both agents kept the report intact. The MCP arm incurred no rejected call, so this does not demonstrate recovery from an actual server error.

The MCP arm submitted fewer Python characters on 10 of 12 tasks and 33.8% fewer overall. Five preservation tasks accounted for 6,966 of the 9,343 characters saved. The MCP arm executed **13 more snippets**. Median first-to-last execution windows were 25.0 seconds for Python and 21.2 seconds with MCP. These are descriptive observations from one run. They do not establish faster completion or lower cost.

### What the two agents could use

On 26 December 2026, the operator prepared one random trial and matched the second arm with `prepare --match`. Both arms received the same 12 inputs, requests and task instructions, including a protected report in the recovery task. The host checked for cross-task target reuse. It staged one task at a time per arm. There was one attempt per task per arm, with repairs and retries allowed within that attempt.

Each attempt used a fresh Codex subagent conversation (GPT-6, same inherited model settings). The Python environment was CPython 3.12.14 with the standard library, NumPy 2.3.5 and Trimesh 5.2.2. NetworkX 3.7 was available in both environments. SciPy and Shapely were absent, which limits some optional Trimesh operations. The Python-only environment had no Mesh Repair package. The second arm also had a Python bridge to a real Full MCP stdio server built from the tagged source. Each invocation of the bridge started a new server process on first use. It retained the task workspace across submissions and recorded tool calls with the [recording proxy](../benchmarks/tool_selection/client_proxy.py). No scripted policy selected the tool or the delivery decision.

Workers could submit up to 12 Python snippets per task with a 240-second budget starting at the first snippet. Both received the same instruction to read `TASK.txt` and `request.json`, work only inside their task and produce a decision. The MCP arm also received the instruction to use the server with `tools()`, `tools(name)` and `call(name, **arguments)`. These translate to tool discovery and JSON-RPC tool calls. They provide no task-specific logic. Each snippet ran in a fresh interpreter. The runner restricted file access and process launches with a Python audit hook. Workers shared a host and followed a restricted tool policy. This is process and conversation separation for cooperating workers, with no OS security boundary. Operators withheld the trial seed, other tasks and scores from workers.

### Reading the numbers

The scorer read the delivered files after the workers stopped. A second pass rechecked the original artifacts with the same oracle. The JSON includes input, request and delivered-file hashes, per-task scores and a reduced MCP trace with filenames, tool names and verdicts. The host directory, source snippets, raw logs and generated files remain private. Repeating the commands below creates a different sample.

- A submission is a Python execution request, including inspection, errors and verification. A failed submission ended in an uncaught exception. The agent could still correct it within the same task. `script_chars` counts the submitted Python source, including whitespace and retries. It excludes server implementation, model reasoning, wrapper code, prompts, schemas and tool responses.
- MCP calls count `tools/call` messages. Discovery and initialization are excluded. Calls are nested inside Python submissions.
- `window_seconds` spans the first snippet start through the last snippet finish. It includes pauses between submissions and concurrent work on the same host. Startup before the first request, the final response and grading are excluded. These observations do not measure end-to-end latency. Token and cost data were unavailable.

This is one paired run on ten STLs and two small GLBs. It cannot estimate performance on full production assets, across models or across seeds. The 100-file audit is a different experiment.

## Historical public regression · 0.8.0

[Inspect the case scores](https://liamding.cc/mesh-repair-mcp/verification/#agents) or [download all rows](../benchmarks/generated/study.json). On 26 December 2026, two fresh Codex subagents (GPT-6) each received the same twelve public inputs in a shared-directory layout. One used Python with NumPy and Trimesh, the other used a Full MCP stdio session. Each chose its own strategy. Both preserved 5/5, repaired 4/4 and withheld 3/3. The MCP trace recorded 16 calls and no rejected calls. The agent avoided an existing output directory. The scripted MCP control explicitly retries a rejected request.

**These scores describe the public regression only.** In the shared workspace,
input 01 was the answer to repairs 03, 07 and 12. Input 04 was the answer
to 10. Copying these two files across folders earns all four repair credits
without performing a repair. This establishes a shortcut. It does not show
that either agent used it.
These earlier runs each cover one set of public fixtures. They give no estimate of a model advantage, token savings or production success. No comparable token billing or end-to-end agent timing was available. A Blender Python cleanup recipe is included among the seven scripted controls. External Blender MCP or other providers can be scored with the same grader, and have no recorded model results in this study.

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
