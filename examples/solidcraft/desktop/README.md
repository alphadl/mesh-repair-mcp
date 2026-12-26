# Check a part from SolidCraft desktop

Check an exported STL from the terminal or register **Mesh Repair** as a local app. Read the measurements in a local HTML report or the optional SolidCraft panel. The viewer leaves the input unchanged. It uses the read-only `mesh-repair check --json` command from Mesh Repair MCP 0.10.0.

## Install the viewer

Install Python 3.10+ with pip. [Download the setup ZIP with two STL samples](https://liamding.cc/mesh-repair-mcp/solidcraft/mesh-repair-view-setup.zip) and extract the entire folder. Review the scripts first. The example runs without SolidCraft, a separate model download or administrator access.

- **macOS** — Open `install.command` or run `python3 -I install.py --open` in the extracted directory.
- **Windows** — Open `install.cmd` or run `py -3 -I install.py --open` in the extracted directory.
- **Linux** — Run `python3 -I install.py --open`. Some distributions package `venv` separately.

Setup installs Mesh Repair MCP 0.10.0 and its dependencies from PyPI in a new folder under `~/MeshRepairTools`. It checks both plates against one drawing. **Start-here.html** opens with the two local reports, a command for your own STL and optional panel instructions. If no browser opens, use the path printed at the end. Omit `--open` for a terminal-only install.

| Sample | Measured spacing | Expected verdict |
| --- | --- | --- |
| offset.stl | 40.08 mm | `failed` — the holes pass individually but exceed the spacing limit by 0.03 mm. |
| nominal.stl | 40.00 mm | `ready` — both centers and their spacing pass. |

The setup ZIP includes compact SolidCraft exports. Running the installer from a source checkout without the `sample` folder generates equivalent example dimensions locally. The start page identifies the source. The sample checks use their own `sample/reports` folder so they leave your last real check intact. To preview the samples in [Mesh Check Viewer](../plugin/), grant read access to this folder and use the two commands on the page. Refresh after each check. For your own files switch to the [regular report folder](#read-the-result).

**Try the MCP server.** Expand **Try Mesh Repair MCP in an agent** on the start page. It has a client configuration with absolute paths to your installed server and a prompt containing the sample drawing. The installer leaves your client settings unchanged. The agent gets its results directly from `mesh_check`. Use `mesh-repair-view` to update the panel.

Keep the new environment in place. It includes the installed program and `Send-to-App.txt` for optional registration. Remove the target in SolidCraft before deleting the environment. Each install creates a new folder so your previous registration stays intact.

If you already use a virtual environment, `python -m pip install mesh-repair-mcp==0.10.0` includes the viewer. Use `command -v mesh-repair-view` on macOS/Linux or `(Get-Command mesh-repair-view).Source` in PowerShell. No separate package is required.

## Check an STL directly

Open the [editable plate on Workshop](https://workshop.solidcraft.io/model/alphadl/parametric-two-hole-mounting-plate) by @alphadl ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)) to change `pitch`. For a ready-made pair, extract the [plate download](https://liamding.cc/mesh-repair-mcp/solidcraft/plate-replay.zip) and run **one command at a time** in that directory. Use the full executable path printed by the installer if the command is outside PATH.

```sh
mesh-repair-view --contract=plate.json offset.stl
mesh-repair-view --contract=plate.json nominal.stl
```

The first run should report `failed` at 40.08 mm and exit 1. The second should report `ready` at 40.00 mm and exit 0. Each run replaces the snapshot. To compare the two in SolidCraft, [view the result](#read-the-result) after each command. For your own part, use its exported STL and matching drawing.

## macOS picker workaround

On macOS with SolidCraft 0.68.0 through 0.69.1, use the terminal command in **Start-here.html**. In our 0.68.0 test, **Add app** left the program path empty and showed `<program>` in the command preview. The selected executable appeared in the custom slicer list. [Upstream PR #35893](https://github.com/tangency-labs/solidcraft/pull/35893) has merged, but [0.69.1](https://github.com/tangency-labs/solidcraft/blob/v0.69.1/crates/ui-egui/src/dialogs_save_mesh.rs#L633-L638) does not include the fix.

1. If the path stays empty, **stop choosing the program**. Repeating the selection can add extra entries.
2. Open the **Send to Slicer** dropdown. Hover over the newly added entry and confirm that the tooltip matches the program you just selected. Press **Delete** only on that accidental entry. Leave existing slicers alone.
3. [Check the STL directly](#check-an-stl-directly) and open the HTML report or refresh the panel. This works without registering an app.

## Register a target

In SolidCraft desktop, select **Insert → Files → Send to App → Add app…**. Name it **Mesh Repair** and choose the installed program. On macOS and Linux select the executable in `bin`. On Windows select the generated `.exe`. SolidCraft [rejects script interpreters and script files](https://github.com/tangency-labs/solidcraft/blob/v0.68.0/crates/engine/src/apps.rs#L106-L127). The browser edition cannot start local apps.

Continue only if the intended executable appears in the form. Choose one of the following configurations. Each argument goes on its own line. Replace example paths with absolute paths and leave spaces unquoted. Keep `{file}` literal.

### Check the STL that SolidCraft sends

Choose **STL** as the only format. Use this single argument for a basic solid check.

```text
{file}
```

Add a line such as `--contract=/absolute/path/to/drawing.json` for your own dimensions and tolerances. The [sample contract](../../cad/plate.json) applies only to the two-hole plate. The default STL for this plate has nine Z levels. Version 0.7.0 can measure it when the walls stay straight. If a different file returns `needs_review`, leave it pending until the unresolved checks are covered.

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

To view the result in SolidCraft 0.68.0 on macOS, follow these steps.

1. Install [Mesh Check Viewer from Workshop](https://workshop.solidcraft.io/plugin/alphadl/mesh-check-viewer) and [grant read access](../plugin/) to the report root containing `mesh-check.txt`.
2. On the **Model** ribbon, click **Mesh Check Viewer: refresh**. In the **View STL report** window, click **Run** to show the panel.
3. Click **Refresh report** after each check. Choose **Details** and scroll down for the full measurements. **Clear panel** clears the display and keeps the files.

We tested the Workshop package on macOS with the out-of-tolerance plate, expanded its details and cleared the display. The panel reads `mesh-check.txt` from the chosen report root. This four-line ASCII snapshot is replaced on each check. It can be stale if the viewer never started or the directory became unwritable. Use separate report roots for parallel jobs and match the filename and mesh fingerprint to the report.

Scripts can call [`file.apps` and `file.send_to_app`](https://docs.solidcraft.io/guide/files.html#send-to-app) after registration. Request `wait` up to 10000 ms and inspect `exit_code`. A missing exit code is inconclusive. Only 0 passes the requested checks. Code 1 means a failed check, 2 an error, and 3 incomplete coverage requiring review.

With the environment active, run `python examples/solidcraft/desktop/test_viewer.py -v`. This exercises the installed viewer without opening a browser. The design test runs when `solidcraft-cli` is on the executable search path.
