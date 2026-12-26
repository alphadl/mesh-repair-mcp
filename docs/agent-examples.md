# Six STL exports, one drawing

[Compare both workflows](https://liamding.cc/mesh-repair-mcp/integrations/) · [中文报告](https://liamding.cc/mesh-repair-mcp/integrations/zh.html) · [Download the inputs](https://liamding.cc/mesh-repair-mcp/integrations/agent-examples.zip) · [Measurements and input hashes](https://liamding.cc/mesh-repair-mcp/integrations/trace.json)

The same synthetic 60 × 40 × 6 mm plate has two Ø5 mm through-holes at (−20, 0) and (20, 0) mm. We kept the drawing fixed, moved the right hole to X = 20.5 mm, then restored it in CAD and exported again. The drawing permits 40 ± 0.05 mm between centers.

| Export path | Original | Shifted | Corrected in CAD |
| --- | --- | --- | --- |
| build123d-mcp | [40.00 mm · pass](https://liamding.cc/mesh-repair-mcp/integrations/plate-en.html) | [40.50 mm · fail](https://liamding.cc/mesh-repair-mcp/integrations/offset-en.html) | [40.00 mm · pass](https://liamding.cc/mesh-repair-mcp/integrations/restored-en.html) |
| openscad-agent | [40.00 mm · pass](https://liamding.cc/mesh-repair-mcp/integrations/plate_001-en.html) | [40.50 mm · fail](https://liamding.cc/mesh-repair-mcp/integrations/plate_002-en.html) | [40.00 mm · pass](https://liamding.cc/mesh-repair-mcp/integrations/plate_003-en.html) |

All six STLs are closed. The shifted part exceeds the upper limit by 0.45 mm. The table rounds measurements for display. Each exporter's first and third files have identical SHA-256 hashes.

## Recheck the exported files

Unzip the [input archive](https://liamding.cc/mesh-repair-mcp/integrations/agent-examples.zip) and run this in its directory with [uv](https://docs.astral.sh/uv/).

```sh
uvx --from mesh-repair-mcp==0.10.0 mesh-repair auto offset.stl --contract plate.json --inspect-only
```

Expect exit code 1 and a failed hole check in `offset-review/report.html`. Replace `offset.stl` with `restored.stl` and expect exit code 0. Add `--lang zh` for Chinese. Inspection writes reports only. Keep the same `plate.json` for every revision.

## How we obtained the inputs

- For [build123d-mcp](https://github.com/pzfreo/build123d-mcp/tree/0c29c88e332c141471df8099ea2b3ca89e3b4c2a), we called `Session.execute`, `validate` and `export_file` directly on the [mounting plate example](../examples/integrations/README.md#build123d-mcp). The upstream validity gate passed on all three solids.
- For [openscad-agent](https://github.com/iancanderson/openscad-agent/tree/d3f3ebf90ec7c743c5b680ff909085f4e780c331), we ran the unchanged [export script](https://github.com/iancanderson/openscad-agent/blob/d3f3ebf90ec7c743c5b680ff909085f4e780c331/.claude/skills/export-stl/scripts/export-stl.sh) with OpenSCAD WASM (`openscad-wasm` 0.0.4) and 64 segments per hole. The script reported a geometry pass for all three files.

These are manual tests on a single synthetic design. The proposed upstream documentation examples [#520](https://github.com/pzfreo/build123d-mcp/pull/520) and [#3](https://github.com/iancanderson/openscad-agent/pull/3) used Mesh Repair MCP 0.4.0 and were pending review when tested. We reran inspection on the same STL bytes with 0.5.0. Upstream adoption and autonomous agent performance remain unmeasured.

## Rebuild the evidence page

Install this checkout in a Python environment and run the following from the repository root, replacing `extracted-inputs` with the unzipped directory and choosing a new output directory.

```sh
python scripts/build_agent_examples.py --source extracted-inputs --out integration-replay
```

The builder checks the recorded hashes of the six STLs and the drawing, inspects temporary copies and verifies the source bytes again. It regenerates the bilingual reports, trace, ZIP and checksums. Only approved input files and a trace of the measurements enter the ZIP. Local diagnostics, raw HTML reports and file paths stay out of the archive.
