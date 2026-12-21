# Check one FreeCAD solid against a drawing

[PartCheckSTL.FCMacro](PartCheckSTL.FCMacro) makes a fresh STL from one selected solid, runs a local checker on that file and keeps the STL and JSON report together. A plate can have two correctly positioned holes and still fail its spacing requirement. The [replay](replay.py) builds exactly that case with FreeCAD's own cylinders.

## Run the macro

1. From the root of this checkout, install the checker in its own Python 3.10+ environment. On macOS or Linux run the following commands.

   ```sh
   python3 -m venv .venv
   .venv/bin/python -m pip install .
   echo "$PWD/.venv/bin/mesh-repair"
   ```

   On Windows use `py -m venv .venv`, then `.\.venv\Scripts\python.exe -m pip install .`. The program is `.venv\Scripts\mesh-repair.exe`. No Python package installation inside FreeCAD is needed.

2. Copy `PartCheckSTL.FCMacro` into your user macro directory. Use **Macro → Macros…** to see the path. Select one recomputed Part feature or Part Design body in the tree. Choose the entire solid, with no face or edge selected.
3. Run **PartCheckSTL**. Choose the trusted `mesh-repair` program you installed, a [drawing JSON file](../../docs/cad.md) for this part and the folder where you want the results. On macOS, press **⌘⇧G** in the picker to reach a hidden virtual environment.
4. Open the new `FreeCAD-STL-…` folder. Only `ready` means the declared checks passed. `failed` identifies a mismatch and `needs_review` identifies incomplete coverage. Inspect `report.json` and use the corresponding `part.stl` downstream. A cancellation or tool error can leave an STL without a report. Discard that run.

The macro runs the selected executable with the local contract and export paths. Use a program you trust. It installs nothing, sends no files over the network and leaves the document unchanged. The report includes local paths. The external check times out after two minutes. Allow extra time for FreeCAD to tessellate the shape first.

## Try the example

From FreeCAD's Python console, change the three absolute paths in this example. Use a **new** output directory. This creates a temporary document, saves two independent `.FCStd` files and runs the same check as the macro on three exports. It closes only its own document.

```python
import runpy
demo = runpy.run_path("/path/to/mesh-repair-mcp/examples/freecad/replay.py")
demo["replay"]("/path/to/.venv/bin/mesh-repair", "/path/to/freecad-plate-run")
```

For a headless replay, put `freecadcmd` on PATH, activate the virtual environment and run from the checkout root. On macOS the FreeCAD bundle includes `Contents/Resources/bin/freecadcmd`.

```sh
export CHECKER="$(command -v mesh-repair)"
export REPLAY="$PWD/examples/freecad/replay.py"
export RUNOUT="$PWD/freecad-plate-run"
freecadcmd --safe-mode --console 'import os, runpy; runpy.run_path(os.environ["REPLAY"])["replay"](os.environ["CHECKER"], os.environ["RUNOUT"])' </dev/null
```

A successful replay prints the FreeCAD version followed by `passed`. The [example contract](../cad/plate.json) uses millimetres and applies to a 60 × 40 × 6 plate with two Ø5 through-holes along Z. The allowed spacing is 40.00 ± 0.05 mm.

| Export | Hole centers on X (mm) | Spacing (mm) | Expected result |
| --- | --- | --- | --- |
| Offset | −20.04 and +20.04 | 40.08 | Both centers pass, spacing fails |
| Nominal | −20 and +20 | 40.00 | All declared checks pass |
| Parent translated by +3 mm | −17 and +23 | 40.00 | Center positions fail |

For the interactive check, open `offset.FCStd` or `nominal.FCStd` and select **Plate** under **Fixture**. Use the sample contract above. A failed measurement calls for checking the design and its coordinate system, then exporting again.

## Scope

The macro uses FreeCAD's `MeshPart.meshFromShape` with a 0.025 mm absolute linear deflection and a 0.15 radian angular deflection. It works on a copy in global coordinates, including an enclosing Part's placement. Use ordinary solid features directly. Linked instances, assemblies as a whole, multi-solid compounds, drawings and existing mesh objects are outside this example.

STL carries no units. Use the same millimetre coordinates in the contract. A fitted diameter measures the rim samples. For pin fit, add a clearance requirement. These results apply only to the file generated in this run. A separate export with different tessellation settings requires its own check.

This is an independent community macro. Tested with FreeCAD 26.3.0 and Mesh Repair MCP 0.6.0 on macOS arm64. The replay exercises the modelling kernel, mesher, checker and saved reports. It does not drive FreeCAD's graphical file pickers.
