# One request, four local exports

[See the finished card](https://liamding.cc/mesh-repair-mcp/share/) · [Skill source](../skills/mesh-repair/SKILL.md) · [Existing MCP plugins](plugins.md)

## Use the skill

Install [uv](https://docs.astral.sh/uv/getting-started/installation/). In a project with Node.js and a compatible Agent Skills client, run:

```sh
npx skills add alphadl/mesh-repair-mcp --skill mesh-repair
```

Alternatively copy the whole [mesh-repair directory](../skills/mesh-repair), including scripts,
to `.claude/skills/mesh-repair/` for Claude Code or `.agents/skills/mesh-repair/` for Codex.
Start a fresh session. Try `/mesh-repair part.stl` in Claude Code or
`$mesh-repair check part.stl without changing it` in Codex. Clients with natural-language
selection can use “Use the mesh-repair skill to repair a copy of part.stl and show what changed.”

## Run without an agent

From the repository root, run the same script. Its inline dependencies install in an isolated uv environment on first use. They do not change the core package. A first download needs network access. The script processes geometry locally. A connected AI client may still see local paths or results.

```sh
uv run --no-project --script skills/mesh-repair/scripts/repair.py part.stl
```

Open `part-review/share/index.html`. The page works offline. Save a 1200 × 630 PNG, play or save the two-frame GIF, or copy the Markdown table. Each file is also in the same folder. The GIF alternates emphasis on the two measured states. A single-state card highlights the measurements instead of inventing an output. A withheld preview is never a delivered mesh.

- Use `--inspect-only` for a read-only check or `--metrics-only` for cards without a model image. A normal private report still contains local evidence.
- Use `--out-dir new-folder` for another run. Existing files are never overwritten.
- Use `--from-report /path/to/report.json` to make a counts-only card from a previous Auto or GLB result. This summarizes the recorded verdict without rerunning the verifier or opening any model paths from JSON. Only use a report you trust.
- Keep the full HTML, JSON and any face CSV private. The share directory excludes paths, filenames, free-text diagnostics, raw meshes, textures and fingerprints. Preview geometry and numerical counts can still be sensitive. Review before sharing.
- Read the full report for errors and limits. Exit codes 0, 1, 3 and 2 mean scoped pass, failed, review and tool error respectively. Neither an index cleanup nor a geometry pass guarantees printability.

## Check a GLB with a split UV seam

Run these commands from the repository root with the CLI installed. Choose unused output directories.

```sh
mesh-repair glb-demo --out samples
uv run --no-project --script skills/mesh-repair/scripts/repair.py samples/seam.glb --geometry-copy --out-dir checked
```

Open `checked/share/index.html`. The input has four boundary edges. The closed copy has zero. The card shows **Pair rechecked** and **ready** while the original still needs review. Use `geometry.glb` for closed geometry and `render.glb` for textures. Inspect appearance separately. This option only reconstructs exact seams and does not move vertices.

To generate the same measurements without opening the models again, use an existing [Auto](auto.md#static-glb-files) report in a folder without a `share/` subdirectory.

```sh
mesh-repair auto samples/seam.glb --geometry-copy --out-dir recorded
uv run --no-project --script skills/mesh-repair/scripts/repair.py --from-report recorded/report.json
```

For an Auto pair, the card uses `status`, verifies the recorded `export_verified` flag and checks the output references against the pair. The input's `delivery_status` stays separate. For a standalone [GLB audit](glb.md#recover-a-closed-geometry-copy), the pair verdict comes from `geometry_copy.status`. Without a pair, the GLB delivery check uses `delivery_status`. A remaining image declaration mismatch keeps the pair in review even if the geometry passed.

A withheld pair shows input counts only. A review copy or a render file alone is insufficient. An inconsistent approval record stops card generation with exit 2. Imported counts describe the recorded run and cannot establish that files still exist or are unchanged.

## Restore a collar from an approved reference

To reproduce the [reference-guided collar](auto.md#restore-known-missing-faces), use the supplied matching pair:

```sh
uv run --no-project --script skills/mesh-repair/scripts/repair.py examples/meshes/repair-gallery/missing-collar/before.obj --reference examples/meshes/repair-gallery/missing-collar/after.obj --restore-missing --out-dir collar-demo
```

The reference supplies 96 missing triangles. The center bore stays open. Auto leaves holes alone by default.
