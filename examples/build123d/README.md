# Check pin clearance on a build123d STL

Can two exports of the same 5 mm hole fit different pins? The vertices can lie on the same circle while the straight edges between them cut into the opening. A pin 4.90 mm across needs 0.03 mm of radial clearance in this example. Measuring the fitted diameter alone misses the difference.

[pin_fit.py](pin_fit.py) uses build123d Builder Mode to make a 60 × 40 × 6 mm plate with two through-holes. It rebuilds the same part for each export so the second export starts without a cached triangulation. Only the `export_stl` settings change. The script adds the pin requirement to a copy of the [plate drawing](../cad/plate.json) and checks the saved meshes in Python.

## Run the comparison

From a fresh virtual environment in the repository root, use Python 3.12 and a new output directory.

```sh
python -m pip install . "build123d==0.15.0"
python examples/build123d/pin_fit.py fit-run
```

The [build123d 0.15.0 run](https://github.com/alphadl/mesh-repair-mcp/actions/runs/50986203023/job/157405671318) on Ubuntu with Python 3.12 and nanocct 8.0.2.2 produced these measurements.

| Export | Rim vertices per hole | Fitted diameter | Hole spacing | Minimum radial clearance | Verdict |
| --- | ---: | ---: | ---: | ---: | --- |
| Coarse | 18 | 5.000 mm | 40.000 mm | 0.0120 mm | `failed` |
| Fine | 126 | 5.000 mm | 40.000 mm | 0.0492 mm | `ready` |

The coarse mesh leaves only 0.0120 mm of radial clearance, below the required 0.0300 mm. The fine mesh clears that threshold. The script checks this difference in fit because the exact vertex counts and clearances can vary with the CAD kernel.

[CI](../../.github/workflows/test.yml) runs this example with build123d 0.10.0, 0.11.1 and 0.15.0. Each job compares the Python and CLI reports, checks both exit codes and verifies that neither check changes the STL files.

## Use a result in CI

Each output folder contains `part.stl` and `report.json`. Run the individual check to get its own exit code. The fine export should return 0. Change `fine` to `coarse` to get 1.

```sh
mesh-repair check fit-run/fine/part.stl --contract fit-run/pin.json --json
```

In Python, reuse `export_checked` with your own `BuildPart` result, a new folder and your own drawing dictionary. Block delivery unless `result["status"] == "ready"`. To check a file you already exported, call `mesh_check` directly.

```python
import json
from pathlib import Path
from mesh_repair_advanced.cad import mesh_check

drawing = json.loads(Path("fit-run/pin.json").read_bytes())
result = mesh_check("fit-run/fine/part.stl", acceptance=drawing)
print(result["status"], result["checks"]["holes"]["measurements"])
```

STLs have no units. Here each coordinate denotes a millimeter. The clearance calculation uses a straight pin centered on the specified axis through a vertical bore. Printing tolerances, material behavior and assembly alignment need separate allowances. See the [measurement limits](../../docs/cad.md#express-the-design-requirements).
