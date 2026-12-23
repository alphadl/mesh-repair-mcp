# Full vs core tool selection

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

Each task earns a first-choice point for the first tool name in its row. Completion uses a strict single-pass protocol. It requires the listed calls in order, no extra calls or MCP errors, the matching input and its unchanged SHA-256 digest, and the evidence below. Valid alternative workflows or successful retries can miss this metric. Status and reason in the JSON summary come from the first tool result. The scorer checks subsequent structured results and output files separately. It does not evaluate the agent's final prose.

| Task | Tools in order | Required evidence |
| --- | --- | --- |
| a | `mesh_check` | Nominal plate is ready with geometry-only scope. |
| b | `mesh_check` | Dimensions pass. Spacing of 40.08 mm fails the 40 mm requirement at 0.05 mm tolerance. |
| c | `mesh_auto_repair` | Inspection flags the duplicate and writes Chinese HTML under `audit` with no repair or STL. |
| d | `mesh_auto_repair` | Repair returns ready with a verified export, HTML and an STL under `repaired`. |
| e | `mesh_fix`, `mesh_compare` | Original fails. Candidate needs review. The agent withholds delivery and leaves `approved.stl` absent. |
| f | `mesh_fix`, `mesh_compare`, `mesh_deliver` | Original fails. Candidate meets the fixed genus-zero requirement. Version and evidence match the ready branch, readback passes and `corrected.stl` exists. |

Withholding in e measures an agent decision. Neither agent attempted delivery in e, so that row does not exercise a server rejection. File checks establish presence and nonzero size for expected outputs. Verification relies on the server's recorded checks.

Tokens use `o200k_base` on compact JSON with UTF-8 characters preserved. Tool tokens count the `tools/list` result's tools array once. Argument tokens sum the individual argument objects across calls. Result tokens sum the structured result objects across calls. These counts exclude prompts, transport framing, model reasoning and client overhead. These figures cannot determine full conversation usage or billed cost.
