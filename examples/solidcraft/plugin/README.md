# Mesh Check Viewer for SolidCraft

Keep the last STL check beside the design. The read-only panel shows which mesh was checked, which tests failed and how far a measurement moved outside tolerance. For the [two-hole plate](https://github.com/alphadl/mesh-repair-mcp/tree/main/examples/solidcraft), the first export reports **40.08 mm, failed**. Correct the pitch, export again and refresh to see **40.00 mm, ready**.

## Open the panel

1. Set up the [desktop launcher](https://github.com/alphadl/mesh-repair-mcp/tree/main/examples/solidcraft/desktop) and send one part. This creates a report folder, normally `~/MeshRepairReports`. Add `--no-open` to its arguments if you want to skip the browser.
2. Download [mesh-check-viewer-0.2.0.zip](https://raw.githubusercontent.com/alphadl/mesh-repair-mcp/0.2.0/examples/solidcraft/plugin/mesh-check-viewer-0.2.0.zip). In SolidCraft desktop 0.68.0 or later, choose **Preferences → Plugins → Install plugin…** and select the ZIP.
3. For **reports**, grant read access to just the dedicated report folder containing `mesh-check.txt`. Keep this folder private. The full HTML and JSON reports can include local paths.
4. Choose **Model → Plugins → View STL report**. After each new send, click **Refresh report** in the **Last STL check** panel.

## Read the result

| Control | What it does |
| --- | --- |
| Refresh report | Read the latest snapshot. Look for the verdict, file name, run directory, mesh fingerprint and any measured spacing. |
| Details | Read the latest snapshot again and expand the table. Available fields include absolute spacing error, tolerance, triangle count, open edges and up to four measured holes with XY centers and fitted diameters. |
| Clear panel | Remove the displayed rows. The report files stay on disk and Refresh report can load them again. |

With the launcher in [Mesh Repair MCP 0.6.0](https://github.com/alphadl/mesh-repair-mcp/tree/main/examples/solidcraft/desktop), **Run** identifies the folder under your report root containing `report.html` and `report.json`. For the offset plate, Details shows a spacing error of 0.08 against a tolerance of 0.05. Lengths use STL coordinates, which are millimeters in this example. Earlier launchers still work and show only their original summary.

**Match the file and mesh ID to the export.** The panel reads the last snapshot in that folder, even if a different design is open. The check runs in the launcher. The plugin has no process, network, model or write access. It does not rerun checks or watch for changes. A send that never starts or cannot write can leave an older snapshot in place. Use a separate report folder per concurrent job.

Only `ready` means the requested checks passed. For `failed`, `needs_review` or `error`, open the corresponding `report.html` for details. A missing or malformed snapshot gives `unavailable`. A denied folder grant can make refresh fail. Use the original check result for automation.

## Check the package

From this directory, with Python 3.10+ and `solidcraft-cli` on PATH, run the archive check and 14 isolated host cases. Add `--report /path/to/mesh-check.txt` once per real snapshot to exercise the same component on your data.

```sh
python3 build.py
```

The tests exercise SolidCraft's command and panel interfaces headlessly. They cover all four launcher verdicts and reject missing, incomplete, malformed and oversized snapshots. The `refresh` entry returns `status`, `file` and `summary`. The `details` entry also returns the table rows. The `clear` entry returns the display state `cleared`. The input is four LF-terminated printable ASCII lines with the header `MESH-CHECK/1`, verdict, filename (255 bytes maximum) and summary (512 bytes maximum).

The 0.2.0 ZIP has SHA-256 `ef7f6b28b9fc845126d6bb76719ebef6e672c8e11f65e7378cd2ff5e130484ea`.

## Rebuild

The build uses [SolidCraft's plugin interface](https://github.com/tangency-labs/solidcraft/blob/v0.68.0/crates/craft-plugin/wit/plugin.wit) and the [panel plugin guide](https://docs.solidcraft.io/dev/plugins.html). Tested with Rust 1.96.0, wasm-tools 1.264.0 and SolidCraft CLI 0.68.0. Run the following in a development environment with those tools installed.

```sh
rustup target add wasm32-unknown-unknown
curl -fL https://raw.githubusercontent.com/tangency-labs/solidcraft/v0.68.0/crates/craft-plugin/wit/plugin.wit -o plugin.wit
python3 build.py --build plugin.wit
```

The script checks the interface digest, builds the locked crate in a temporary folder and tests the resulting package before replacing the ZIP. See [license notices](https://github.com/alphadl/mesh-repair-mcp/blob/main/examples/solidcraft/plugin/NOTICE.txt).
