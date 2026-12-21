# Check a part from SolidCraft desktop

Send a file to **Mesh Repair** and read the measurements in a local HTML report. The viewer leaves the input unchanged. It uses the read-only `mesh-repair check --json` command from Mesh Repair MCP 0.6.0.

## Install the viewer

Install Python 3.10+ with pip. [Download the setup folder](https://liamding.cc/mesh-repair-mcp/solidcraft/mesh-repair-view-setup.zip), extract it and run the installer for your system. Review the scripts first. No administrator access is needed.

- macOS: open `install.command` or run `python3 -I install.py` in the extracted directory.
- Windows: open `install.cmd` or run `py -3 -I install.py` in the extracted directory.
- Linux: run `python3 -I install.py`. Some distributions package `venv` separately.

The installer creates a fresh environment in `~/MeshRepairTools`, installs Mesh Repair MCP 0.6.0 and its dependencies from PyPI, and checks that both a good and a bad plate get the expected verdicts. It prints the program path and writes `Send-to-App.txt` in that environment. Keep the folder in place. Remove the target in SolidCraft before deleting the environment. Each install creates a new folder so your previous registration stays intact.

If you already use a virtual environment, `python -m pip install mesh-repair-mcp==0.6.0` includes the viewer. Use `command -v mesh-repair-view` on macOS/Linux or `(Get-Command mesh-repair-view).Source` in PowerShell. No separate package is required. Run the example against files in the [plate download](https://liamding.cc/mesh-repair-mcp/solidcraft/plate-replay.zip) from the unpacked directory.

```sh
mesh-repair-view --contract=plate.json nominal.stl
```

## Register a target

In SolidCraft desktop, select **Insert → Files → Send to App → Add app…**. Name it **Mesh Repair** and choose the installed program. On macOS and Linux select the executable in `bin`. On Windows select the generated `.exe`. SolidCraft [rejects script interpreters and script files](https://github.com/tangency-labs/solidcraft/blob/v0.68.0/crates/engine/src/apps.rs#L106-L127). The browser edition cannot start local apps.

Choose one of the following configurations. Each argument goes on its own line. Replace example paths with absolute paths and leave spaces unquoted. Keep `{file}` literal.

### Check the STL that SolidCraft sends

Choose **STL** as the only format. Use this single argument for a basic solid check.

```text
{file}
```

Add a line such as `--contract=/absolute/path/to/drawing.json` for your own dimensions and tolerances. The [sample contract](../../cad/plate.json) applies only to the two-hole plate. The default STL for this plate has nine Z levels. Version 0.6.0 can measure it when the walls stay straight. If a different file returns `needs_review`, leave it pending until the unresolved checks are covered.

### Export a trusted design copy with compact flat faces

Choose **SolidCraft design (.sc)** as the only format for a second target. Install [SolidCraft CLI](https://solidcraft.io/download) and provide the path to its executable (`solidcraft-cli.exe` on Windows). Use the following arguments for the plate demo.

```text
--solidcraft=/absolute/path/to/solidcraft-cli
--contract=/absolute/path/to/examples/cad/plate.json
{file}
```

SolidCraft sends a copy of the whole design, including unselected bodies. Use a trusted local design saved as a SolidCraft archive. The viewer runs `solidcraft-cli run --in … --out … --flat-faces compact` in a fresh report directory. The result applies only to that new STL. For the plate, expect `failed` at 40.08 mm and `ready` at 40.00 mm. Inspect the saved STL before using it downstream.

## Read the result

Each run creates a folder under `~/MeshRepairReports` with `report.html`, `report.json`, and the new STL for a design export. The report includes local paths. Use `--out-dir=/absolute/path/to/reports` to change the location or `--no-open` to suppress the browser. Delete old folders when you no longer need them.

Install [Mesh Check Viewer from SolidCraft Workshop](https://workshop.solidcraft.io/plugin/alphadl/mesh-check-viewer) to see the latest result in the app. Follow the [panel setup](../plugin/) to grant read access to the report folder and refresh after each send. The panel reads `mesh-check.txt` from the chosen report root. This four-line ASCII snapshot is replaced on each check. It can be stale if the viewer never started or the directory became unwritable. Use separate report roots for parallel jobs and match the filename and mesh fingerprint to the report.

Scripts can call [`file.apps` and `file.send_to_app`](https://docs.solidcraft.io/guide/files.html#send-to-app) after registration. Request `wait` up to 10000 ms and inspect `exit_code`. A missing exit code is inconclusive. Only 0 passes the requested checks. Code 1 means a failed check, 2 an error, and 3 incomplete coverage requiring review.

With the environment active, run `python examples/solidcraft/desktop/test_viewer.py -v`. This exercises the installed viewer without opening a browser. The design test runs when `solidcraft-cli` is on the executable search path.
