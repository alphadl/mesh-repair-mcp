# Check UVs and attributes after retopology

Use `blender_audit_attributes` to check which data a Blender mesh carries before repair. Run it again on the transferred copy to compare UV layers, charts and material slots. Use a saved scene or a configured live bridge with the object in Object Mode. [Example with measured results](tool-examples.md#user-content-demo-blender-transfer-attributes)

```json
{
  "name": "blender_audit_attributes",
  "arguments": {
    "blend_path": "/absolute/path/to/character.blend",
    "object_name": "Jacket",
    "uv_tolerance": 0.000001,
    "max_charts": 32
  }
}
```

A chart is a group of polygons connected across mesh edges that have two incident polygons. To connect two polygons, the UVs at both shared endpoints must agree within the tolerance in each UV coordinate. Blender's marked seam flag is counted separately. Two marked neighbors can still have continuous UVs. Disconnected geometry stays in separate charts even when the UV coordinates overlap.

| Audit result | How to read it |
| --- | --- |
| Chart count, largest chart sizes, discontinuous or indeterminate shared edges | Compare the counts per UV layer. `max_charts` limits the list of chart sizes. |
| Clockwise, counterclockwise and collapsed UV triangles, nonfinite UVs | Mirrored UV islands can be intentional. A triangle counts as collapsed when its absolute double area is at most the squared tolerance. |
| Materials, color and generic attributes, vertex groups and shape keys | Check names, and for attributes check their data types and domains. |

The audit reads the base mesh. It accepts up to one million polygon corners and returns up to 256 inventory entries per category. Review the texture pixels, packing overlap, deformed skin and evaluated modifiers in Blender.

## Transferring a channel onto a new mesh copy

```json
{
  "name": "blender_transfer_attributes",
  "arguments": {
    "blend_path": "/absolute/path/to/character.blend",
    "source_object": "JacketOriginal",
    "target_object": "JacketRetopology",
    "output_blend": "/absolute/path/to/jacket-transferred.blend",
    "options": {
      "channels": ["uv", "colors", "vertex_groups"],
      "max_distance": 0.002,
      "named_layer_mode": "merge",
      "missing_source": "preserve"
    }
  }
}
```

Choose `max_distance` in scene world units. The transfer creates a copy of the target and records how many target vertices, corners and faces found a match. `possible_cross_uv_chart_faces` counts target polygons whose matched corner and center samples land on more than one source UV chart. `possible_cross_uv_chart_faces_by_layer` gives separate counts for each UV set using a continuity tolerance of 0.000001 UV units. A nonzero count identifies faces to inspect or split. Seams entirely between the samples can escape this check.

| Option | Effect on the candidate |
| --- | --- |
| `missing_source: "preserve"` (default) | Retains the target channel when the requested source data is absent. The channel report records `not_present` and `target_preserved`. Target custom normals survive when the source only supplies calculated normals. |
| `missing_source: "error"` | An absent requested source channel fails the transfer and discards the candidate. |
| `named_layer_mode: "merge"` | Transfers UVs, colors and groups by name. Available source layers update matching target layers. Target-only names remain. Existing matching weights at vertices outside the distance limit remain. |
| `named_layer_mode: "replace"` | For a present and requested UV, color or group channel, removes target-only names on the copy. Matching UV layers and compatible color layers retain the target's values at unmatched samples. Vertex groups are rebuilt from source weights. |
| `named_layer_mode: "legacy"` (default) | Keeps target-only UV and color names. Rebuilds the set of groups when source groups exist. |

The named-layer option covers UVs, color attributes and vertex groups. Material transfer assigns source slots to matched polygons and preserves the relevant target slots for unmatched polygons. Relative shape-key transfer rebuilds the key set from the source. Incompatible same-name color schemas require rebuilding the layer, which can reset its unmatched samples. Review differences at ambiguous boundaries and deform the candidate in Blender before accepting it.
