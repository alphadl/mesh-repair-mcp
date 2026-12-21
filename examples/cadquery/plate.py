"""Editable CadQuery model for CQ-editor, CQGI and cadquery-mcp. Units are mm."""

import cadquery as cq

pitch = 40.08
diameter = 5.0

result = (
    cq.Workplane("XY")
    .box(60, 40, 6)
    .faces(">Z")
    .workplane()
    .pushPoints([(-pitch / 2, 0), (pitch / 2, 0)])
    .hole(diameter)
)

if "show_object" in globals():
    show_object(result)
