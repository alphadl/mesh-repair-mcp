# Mesh Check Viewer for SolidCraft

Keep the last STL check beside the design. The read-only panel shows the mesh ID, failed checks and measured spacing. Try the [editable Workshop plate](https://workshop.solidcraft.io/model/alphadl/parametric-two-hole-mounting-plate) by @alphadl ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)). Set `pitch` to 40.08 mm to see the spacing failure. Change it to 40.00 mm, export again and recheck to see the corrected result.

## Create a report first

[Download the desktop setup](https://liamding.cc/mesh-repair-mcp/solidcraft/mesh-repair-view-setup.zip) and [run the installer](https://github.com/alphadl/mesh-repair-mcp/tree/main/examples/solidcraft/desktop). Open **Start-here.html** and copy the sample report folder shown under **Try the optional SolidCraft panel**. The latest sample is `nominal.stl` at 40.00 mm. Follow the steps below and use the two commands on the start page to switch samples. Each writes to that same sample folder.

Already installed? From the extracted [plate example](https://liamding.cc/mesh-repair-mcp/solidcraft/plate-replay.zip), run the following command. This intentionally fails the spacing check and writes the local report, normally under `~/MeshRepairReports`.

```sh
mesh-repair-view --contract=plate.json offset.stl
```

You can use the launcher without registering **Send to App**. On macOS with SolidCraft 0.68.0, if the picker leaves `<program>` in the preview, stop selecting it. We saw the program added as a custom slicer. [Remove the accidental entry](https://github.com/alphadl/mesh-repair-mcp/tree/main/examples/solidcraft/desktop#macos-picker-workaround) and use the command above. [Upstream PR #35893](https://github.com/tangency-labs/solidcraft/pull/35893) tracks this issue.

## Open the panel

1. Get [Mesh Check Viewer from Workshop](https://workshop.solidcraft.io/plugin/alphadl/mesh-check-viewer) or download [mesh-check-viewer-0.2.0.zip](https://raw.githubusercontent.com/alphadl/mesh-repair-mcp/0.2.0/examples/solidcraft/plugin/mesh-check-viewer-0.2.0.zip). In SolidCraft desktop 0.68.0 or later, choose **Preferences → Plugins → Install plugin…** and select the ZIP.
2. For **reports**, grant read access to just the dedicated report folder containing `mesh-check.txt`. Keep this folder private. The full HTML and JSON reports can include local paths.
3. On the **Model** ribbon, click **Mesh Check Viewer: refresh**. In the **View STL report** window, click **Run** to show the **Last STL check** panel.
4. Choose **Details** and scroll down to see all the rows. **Clear panel** clears the display. If using the separate plate download, try the corrected part with `mesh-repair-view --contract=plate.json nominal.stl` in the same directory and click **Refresh report**.

On macOS with SolidCraft desktop 0.68.0, we used the Workshop package to read the failed check, inspect the details and clear the panel.

## Read the result

| Control | What it does |
| --- | --- |
| Refresh report | Read the latest snapshot. Look for the verdict, file name, run directory, mesh fingerprint and any measured spacing. |
| Details | Read the latest snapshot again and expand the table. Available fields include absolute spacing error, tolerance, triangle count, open edges and up to four measured holes with XY centers and fitted diameters. |
| Clear panel | Remove the displayed rows. The report files stay on disk and Refresh report can load them again. |

With the launcher in [Mesh Repair MCP 0.6.0](https://github.com/alphadl/mesh-repair-mcp/tree/main/examples/solidcraft/desktop), the **Run** row identifies the folder under your report root containing `report.html` and `report.json`. For the offset plate, Details shows a spacing error of 0.08 against a tolerance of 0.05. Lengths use STL coordinates, which are millimeters in this example. Earlier launchers still work and show only their original summary.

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
