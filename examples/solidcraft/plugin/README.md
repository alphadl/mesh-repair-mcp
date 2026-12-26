# Mesh Check Viewer for SolidCraft

See the latest local STL check beside your design. Mesh Repair MCP runs the check through its desktop launcher. This panel reads the result and never changes the model.

## Try two real exports

1. Open the [desktop setup guide](https://github.com/alphadl/mesh-repair-mcp/tree/main/examples/solidcraft/desktop) and download the setup ZIP. Extract the whole folder, review the scripts and run the installer with Python 3.10+ and pip. It installs Mesh Repair MCP 0.10.0 in a new environment.
2. Open **Start-here.html** at the printed path. Both hole centers pass on both plates. One plate fails at 40.08 mm spacing. The corrected plate passes at 40.00 mm.
3. Download this plugin from [Workshop](https://workshop.solidcraft.io/plugin/alphadl/mesh-check-viewer). In SolidCraft desktop choose **Preferences → Plugins → Install plugin…** and select the [plugin ZIP](https://raw.githubusercontent.com/alphadl/mesh-repair-mcp/0.2.0/examples/solidcraft/plugin/mesh-check-viewer-0.2.0.zip). Grant **reports** read access only to the sample report folder shown on the start page.
4. Choose **Model → Mesh Check Viewer: refresh → Run**. Expect `nominal.stl` and `ready`. Run the offset command from the start page, click **Refresh report** and look for `offset.stl` and `failed`. Choose **Details** for the measurements.

## Check your own export

Copy the command for your STL from the start page. To check dimensions, add a drawing that matches your part. Point the panel at the folder containing your own `mesh-check.txt` after the first check. Keep this folder private. The HTML and JSON reports can contain local paths.

Try editing `pitch` on the [two-hole Workshop plate](https://workshop.solidcraft.io/model/alphadl/parametric-two-hole-mounting-plate) by @alphadl ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)). Export a fresh STL after each change. The start page also includes an optional MCP client configuration and a prompt for comparing both samples. Agent calls return their results in the client. Use the launcher to update the panel.

On macOS with SolidCraft 0.68.0 through 0.69.1, use the terminal commands first. If **Send to App** still shows `<program>` after selection, stop and [check for an accidental slicer entry](https://github.com/alphadl/mesh-repair-mcp/tree/main/examples/solidcraft/desktop#macos-picker-workaround). [Upstream fix](https://github.com/tangency-labs/solidcraft/pull/35893).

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
