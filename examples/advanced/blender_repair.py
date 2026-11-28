"""Run inside Blender's Python Console or Text Editor (add the checkout's src directory to sys.path).

The input object's transform and materials remain on the repaired copy.
Original geometry/visibility is never changed. Floating-point BVH inspection
can produce needs_review; review the report before explicit writeback.
"""

import bpy
from mesh_repair_advanced import RepairPolicy, RepairSession
from mesh_repair_advanced.adapters.blender import from_object, apply_to_object

original = bpy.context.active_object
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
