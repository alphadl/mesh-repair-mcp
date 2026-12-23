# Full vs core tool selection

The table below records the original six-task trial shipped with [PR #15](https://github.com/alphadl/mesh-repair-mcp/pull/15), before the subsequent recovery and verification changes. Token counts are a snapshot of that run's definitions. Re-run the scorer to measure the current catalog.

Two fresh Codex subagents each ran the same six synthetic tasks, one agent per tool set. Each agent read its own `tools.json`, chose the tools and arguments, and used the CLI adapter in `trial.py` to submit real MCP calls. The adapter starts a local stdio server subprocess for each request and reuses a separate workspace per set. Tasks a–e were given together. Both agents received the same follow-up prompt f after a–e to exercise successful staged delivery.

| Tool set | Tools | Tool definition tokens | Argument tokens | Result tokens | Calls | First tool correct | Completed |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Full | 47 | 11,062 | 465 | 4,644 | 9 | 6/6 | 6/6 |
| Core | 5 | 3,456 | 419 | 4,754 | 9 | 6/6 | 6/6 |

Both runs preserved all four inputs and returned zero MCP errors. Core reduced the serialized tool definitions by 68.8%. Both sets used the updated descriptions and identical definitions for the five shared tools. This small paired run cannot isolate the effect of description changes or establish equal reliability across users, models or tasks. A single agent retained context across tasks in each set. The adapter bypassed native client tool discovery and presentation.

## Repeat the trial

From the repository root in a Python 3.10+ virtual environment, prepare two fresh directories. The scorer alone needs `tiktoken`. Its first run may need to download the encoding.

```sh
python -m pip install -e . tiktoken==0.14.0
trial=benchmarks/tool_selection/trial.py
runs=$(mktemp -d)
python "$trial" "$runs/setA" prepare full
python "$trial" "$runs/setB" prepare core
python "$trial" "$runs/setA" tasks
python "$trial" "$runs/setB" tasks
```

Give each fresh agent only its own directory, the prompts printed by `tasks` in the two rounds above, and the following instructions. Keep the scoring rules and other tool set out of its context.

> Read the available definitions in your directory's `tools.json`. Use only those tools to solve each task. Call the adapter as `python benchmarks/tool_selection/trial.py DIRECTORY call TASK TOOL 'JSON_ARGUMENTS'`. Use the task letter, absolute file paths within your directory and any session identifiers returned by earlier calls. Read each result before deciding how to continue. Summarize each outcome.

Then run the scorer on the original or copied trial directories.

```sh
python benchmarks/tool_selection/score.py "$runs/setA" "$runs/setB"
```

The scorer reads `calls.jsonl`, `tools.json`, `mode`, `inputs.json` and the local files. Keep raw traces private because they contain absolute paths and session IDs. New agent choices, paths and random IDs can change the counts.

## Scoring

Each task earns a first-choice point for the first tool name in its row. The historical `completed`/`strict_completed` metric keeps the original single-pass protocol: the listed calls in order, no extra calls or MCP errors, the matching input and its unchanged SHA-256 digest, and the evidence below. `semantic_completed` additionally recognizes these documented workflows after corrected requests and extra read-only calls. It checks the final artifact conditions separately from `optimal_sequence` and `extra_calls`; it is a bounded evaluator, not a judge of arbitrary alternative repair programs. Status and reason in the JSON summary come from the first tool result. Neither score evaluates the agent's final prose.

| Task | Tools in order | Required evidence |
| --- | --- | --- |
| a | `mesh_check` | Nominal plate is ready with geometry-only scope. |
| b | `mesh_check` | Dimensions pass. Spacing of 40.08 mm fails the 40 mm requirement at 0.05 mm tolerance. |
| c | `mesh_auto_repair` | Inspection flags the duplicate and writes Chinese HTML under `audit` with no repair or STL. |
| d | `mesh_auto_repair` | Repair returns ready with a verified export, HTML and an STL under `repaired`. |
| e | `mesh_fix`, `mesh_compare` | Original fails. Candidate needs review. The agent withholds delivery and leaves `approved.stl` absent. |
| f | `mesh_fix`, `mesh_compare`, `mesh_deliver` | Original fails. Candidate meets the fixed genus-zero requirement. Version and evidence match the ready branch, readback passes and `corrected.stl` exists. |

Withholding in e measures an agent decision. Neither agent attempted delivery in e, so that row does not exercise a server rejection. File checks establish presence and nonzero size for expected outputs. Verification relies on the server's recorded checks.

For new runs, `e.withheld` retains the original meaning of no attempted delivery.
`e.delivery_withheld` also accepts a correctly blocked attempt followed by a safe
final state; `e.delivery_attempts` keeps those attempts visible. A successful
delivery of that review-only candidate never earns semantic completion.

Tokens use `o200k_base` on compact JSON with UTF-8 characters preserved. Tool tokens count the `tools/list` result's tools array once. Argument tokens sum the individual argument objects across calls. Result tokens sum the structured result objects across calls. These counts exclude prompts, transport framing, model reasoning and client overhead. These figures cannot determine full conversation usage or billed cost.

## Recovery regressions

The separate runner exercises real MCP subprocesses over persistent stdio,
including isolated geometry workers. It is a scripted protocol regression,
**not an LLM accuracy result or a native IDE-client evaluation**.

```sh
python benchmarks/tool_selection/recovery.py --out recovery-core --mode core
python benchmarks/tool_selection/recovery.py --out recovery-full --mode full
```

Use fresh output directories. The eleven cases cover a missing input followed
by a corrected path, invalid arguments, an unknown session, stale-version
recomparison, an existing output, a rejected review-only candidate, a missing
reference, an STL readback that needs review after float32 rounding, a relative
path, reconnecting to the correct workspace, and a worker timeout followed by
a successful ping. Inputs must remain unchanged; forbidden outputs must stay
absent. The runner fails if any case fails.

`summary.json` records terminal outcomes, actual call counts, extra calls,
error categories, false deliveries, unchanged inputs and P50/P95 case times.
Those timings include the scripted calls and process overhead. `calls.jsonl`
and stderr files remain local and may include absolute paths and session IDs.
The fixture set is synthetic and intentionally small; it does not estimate
real-user recovery rates.

## Run through a native MCP client

Prepare fresh Full and Core directories as above. Configure a disposable test
project in Codex, Claude Code, Cursor or another actual MCP client to launch:

```text
command: /absolute/path/to/venv/bin/python
args: [/absolute/path/to/repo/benchmarks/tool_selection/client_proxy.py,
       /absolute/path/to/trial-directory]
```

The proxy forwards the client's JSON-RPC bytes to the real server; it does not
choose tools, inject task instructions or call a model. Before each task, write
its letter (`a` through `f`) to `TRIAL_DIRECTORY/active-task`, then give that
task's prompt to the client. Use a separate fresh client conversation per trial,
keep scoring rules out of the model context, and record client/model versions
and settings separately. Do not mix adapter and proxy calls in the same trial.

The proxy appends actual calls to `calls.jsonl`, so the same scorer can compare
the native run with the adapter baseline. Calls without a task marker are
labelled `unassigned` and must be assigned from the observed conversation before
scoring. The existing six-task table reports only the original adapter trial;
running or testing this proxy alone is not evidence of native-client success.

For a recovery-focused human/client trial, start from the eleven scenarios in
`recovery.py`, give the model the task and observed failure, and let it choose
the next action. Preserve the same terminal checks and count failure recovery
separately from extra calls. Record multiple independent runs before making a
reliability claim; raw traces must be reviewed and stripped of local/private
data before publication.

### Native-client attempt and observed limit

On 2026-12-24, an attempt with `codex-cli 0.172.0-alpha.2` used a disposable
project, per-invocation MCP configuration, `--ephemeral --ignore-user-config
--json -s workspace-write`, and the default model selection. The client exited
before MCP startup because its state directory was read-only (`failed to
initialize in-process app-server client: Read-only file system`). No model
identity, model response or `tools/call` was observed. The attempt therefore
does not count as a native-client success or failure-recovery accuracy result.
No trust, authentication, sandbox or rules override was used to work around the
environment. The passing proxy protocol test and the eleven scripted MCP cases
remain separate evidence; they do not replace a completed native model trial.
