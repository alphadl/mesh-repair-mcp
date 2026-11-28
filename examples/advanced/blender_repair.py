"""Open this file in Blender's Text Editor, select a mesh, and choose Run Script.

Read the inspection and repair results in Blender's console. The final two
commented lines create a copy if you choose to keep the candidate.
"""

from pathlib import Path
import sys

import bpy

source = Path(__file__).resolve().parents[2] / "src"
if str(source) not in sys.path:
    sys.path.insert(0, str(source))

from mesh_repair_advanced import RepairPolicy, RepairSession
from mesh_repair_advanced.adapters.blender import from_object, apply_to_object

original = bpy.context.active_object
if original is None or original.type != "MESH":
    raise ValueError("Select a mesh object before running this example")

session = RepairSession(
    from_object(original, evaluated=False),
    backend="blender",
    policy=RepairPolicy.for_profile("surface"),
)
print(session.inspect())
# Explicit agent action; failed acceptance gates roll back the candidate.
print(session.apply("orient"))
print(
    session.apply(
        "fix_self_intersections",
        {
            "max_rounds": 12,
            "iterations": 4,
            "strength": 0.45,
        },
    )
)
result = session.result()
print(result.to_dict())
# Execute only after reviewing shape change and the diagnostic limitations.
# copy = apply_to_object(original, result.mesh)
# bpy.context.view_layer.objects.active = copy
