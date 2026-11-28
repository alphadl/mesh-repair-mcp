"""Finite, parameter-validated repair actions exposed to planning agents."""

from __future__ import annotations
from copy import deepcopy
import math
from pathlib import Path

OPERATIONS = {
    "clean": {
        "description": "Remove exact duplicate vertices/faces, zero-area faces and unused vertices.",
        "permission": None,
        "parameters": {"distance": "number"},
    },
    "orient": {
        "description": "Orient face winding. By default retain authored closed-shell signs where bounds overlap. Solid mode uses nesting depth and independent mode faces each shell outward.",
        "permission": None,
        "parameters": {"shell_mode": "string"},
    },
    "fill_holes": {
        "description": "Close boundary loops, optionally limited by a selected region and loop size.",
        "permission": "allow_fill_holes",
        "parameters": {"max_edges": "integer", "region": "object"},
    },
    "fix_self_intersections": {
        "description": "Attempt local intersection repair; may soften surface relief.",
        "permission": None,
        "parameters": {
            "max_rounds": "integer",
            "iterations": "integer",
            "strength": "number",
        },
    },
    "voxel_remesh": {
        "description": "Reconstruct geometry; may erase thin walls, cavities and fine details.",
        "permission": "allow_voxel_remesh",
        "parameters": {"voxel_size": "number", "max_voxel_num": "integer"},
    },
    "union_components": {
        "description": "Boolean-union closed components, changing assembly structure.",
        "permission": "allow_union",
        "parameters": {},
    },
    "remove_nested_shells": {
        "description": "Remove internal shells, including potentially legitimate cavity walls.",
        "permission": "allow_component_removal",
        "parameters": {},
    },
    "collapse_short_edges": {
        "description": "Collapse edges below an explicit threshold in mesh coordinate units.",
        "permission": None,
        "parameters": {"length_threshold": "number"},
    },
    "weld_vertices": {
        "description": "Merge nearby selected vertices with an explicit distance; connectivity may change.",
        "permission": "allow_topology_change",
        "parameters": {"distance": "number", "region": "object"},
    },
    "remove_loose_geometry": {
        "description": "Remove unreferenced vertices only; MeshData has no standalone wire-edge channel.",
        "permission": None,
        "parameters": {},
    },
    "dissolve_degenerate": {
        "description": "Remove duplicate/invalid faces and collapse degenerate edges within an explicit tolerance.",
        "permission": "allow_topology_change",
        "parameters": {"distance": "number"},
    },
    "smooth_region": {
        "description": "Smooth only selected vertices; outside vertex positions remain unchanged.",
        "permission": "allow_shape_edit",
        "parameters": {
            "region": "object",
            "iterations": "integer",
            "strength": "number",
        },
    },
    "decimate": {
        "description": "Simplify the whole mesh toward an explicit face target or ratio; no attribute correspondence is promised.",
        "permission": "allow_decimation",
        "parameters": {"target_faces": "integer", "ratio": "number"},
    },
    "solidify": {
        "description": "Give an open surface thickness; creates walls and changes topology.",
        "permission": "allow_solidify",
        "parameters": {"thickness": "number", "offset": "number"},
    },
    "remove_components": {
        "description": "Delete explicitly identified connectivity components; never guesses which pieces are garbage.",
        "permission": "allow_component_removal",
        "parameters": {"component_indices": "array"},
    },
    "repair_non_manifold": {
        "description": "Split non-manifold edge/fan connections into surface patches; may create open boundaries and requires reinspection.",
        "permission": "allow_topology_change",
        "parameters": {"strategy": "string"},
    },
    "delete_faces": {
        "description": "Delete explicitly selected triangles; optionally remove vertices left unused. Never selects garbage automatically.",
        "permission": "allow_topology_change",
        "parameters": {"region": "object", "remove_unused_vertices": "boolean"},
    },
    "split_edges": {
        "description": "Subdivide selected edges at exact midpoints and retain surface connectivity; edge IDs refer to lexicographically sorted undirected vertex pairs of this triangle snapshot.",
        "permission": "allow_topology_change",
        "parameters": {"edge_indices": "array"},
    },
    "collapse_edges": {
        "description": "Collapse explicitly indexed edges, optionally requiring every selected edge to be at most max_length.",
        "permission": "allow_topology_change",
        "parameters": {"edge_indices": "array", "max_length": "number"},
    },
    "flip_edges": {
        "description": "Flip explicitly indexed interior triangle edges when the local topology permits it.",
        "permission": "allow_topology_change",
        "parameters": {"edge_indices": "array"},
    },
    "bisect_plane": {
        "description": "Cut selected geometry by an explicit plane; optional side removal changes topology and does not cap the cut.",
        "permission": "allow_topology_change",
        "parameters": {
            "plane_co": "array",
            "plane_no": "array",
            "clear_inner": "boolean",
            "clear_outer": "boolean",
            "region": "object",
        },
    },
    "bridge_boundaries": {
        "description": "Bridge two explicitly ordered, disjoint complete boundary loops of equal length. Do not repeat the first vertex.",
        "permission": "allow_topology_change",
        "parameters": {"loop_a": "array", "loop_b": "array", "twist_offset": "integer"},
    },
    "stitch_boundaries": {
        "description": "Weld corresponding vertices of two explicit equal-length boundary loops within max_distance; do not repeat the first vertex.",
        "permission": "allow_topology_change",
        "parameters": {
            "loop_a": "array",
            "loop_b": "array",
            "twist_offset": "integer",
            "max_distance": "number",
        },
    },
    "fill_patch": {
        "description": "Fill one explicitly ordered complete boundary loop, optionally fairing the patch; requires topology-change and hole-filling permission.",
        "permission": "allow_topology_change",
        "additional_permissions": ["allow_fill_holes"],
        "parameters": {"loop": "array", "fair_iterations": "integer"},
    },
    "remesh_region": {
        "description": "Subdivide and smooth a selected region with optional reference projection and bounded planar short-edge collapses and quality-improving flips. Requires topology-change and shape-edit permission.",
        "permission": "allow_topology_change",
        "additional_permissions": ["allow_shape_edit"],
        "parameters": {
            "region": "object",
            "target_edge_length": "number",
            "max_edge_edits": "integer",
            "iterations": "integer",
            "preserve_boundary": "boolean",
            "preserve_sharp_angle": "number",
            "project": "boolean",
        },
    },
    "project_to_reference": {
        "description": "Move selected existing vertices toward an explicit reference triangle mesh within max_distance; preserves triangle indexing.",
        "permission": "allow_shape_edit",
        "parameters": {
            "region": "object",
            "reference_path": "string",
            "max_distance": "number",
            "blend": "number",
        },
    },
    "repair_thin_walls": {
        "description": "Attempt bounded local thickening of selected vertices using sampled opposing surfaces; not an exact global wall-thickness certificate.",
        "permission": "allow_shape_edit",
        "parameters": {
            "region": "object",
            "min_thickness": "number",
            "max_displacement": "number",
        },
    },
    "cut_intersections": {
        "description": "Subdivide non-coplanar crossings into separate per-sheet curves. Propagate split vertices across indexed manifold edges. Ambiguous contacts, coplanar overlaps and incomplete searches are rejected.",
        "permission": "allow_topology_change",
        "parameters": {
            "tolerance": "number",
            "max_pairs": "integer",
            "max_tests": "integer",
        },
    },
}


def _region_schema():
    index = {"type": "integer", "minimum": 0}
    triple = {
        "type": "array",
        "items": {"type": "number"},
        "minItems": 3,
        "maxItems": 3,
    }
    return {
        "type": "object",
        "properties": {
            "vertex_indices": {"type": "array", "items": index, "minItems": 1},
            "face_indices": {"type": "array", "items": index, "minItems": 1},
            "bounds": {
                "type": "object",
                "properties": {"min": triple, "max": triple},
                "required": ["min", "max"],
                "additionalProperties": False,
            },
            "component": index,
            "rings": {"type": "integer", "minimum": 0, "maximum": 10},
            "fingerprint": {
                "type": "string",
                "description": "Fingerprint of the exact triangle snapshot; a stale selector is rejected.",
            },
        },
        "additionalProperties": False,
        "oneOf": [
            {"required": [key]}
            for key in ("vertex_indices", "face_indices", "bounds", "component")
        ],
    }


def _advanced_schemas():
    indices = {
        "type": "array",
        "items": {"type": "integer", "minimum": 0},
        "minItems": 1,
        "uniqueItems": True,
    }
    edge_indices = indices | {
        "maxItems": 100_000,
        "description": "IDs in the lexicographically sorted unique undirected edge list of this exact triangle snapshot.",
    }
    loop = indices | {
        "minItems": 3,
        "description": "Ordered complete boundary vertex IDs, without repeating the first vertex.",
    }
    vector = {
        "type": "array",
        "items": {"type": "number"},
        "minItems": 3,
        "maxItems": 3,
    }
    positive = {"type": "number", "exclusiveMinimum": 0}
    definitions = {
        "delete_faces": (
            {
                "region": _region_schema(),
                "remove_unused_vertices": {"type": "boolean", "default": False},
            },
            ["region"],
        ),
        "split_edges": ({"edge_indices": edge_indices}, ["edge_indices"]),
        "collapse_edges": (
            {"edge_indices": edge_indices, "max_length": positive},
            ["edge_indices"],
        ),
        "flip_edges": ({"edge_indices": edge_indices}, ["edge_indices"]),
        "bisect_plane": (
            {
                "plane_co": vector,
                "plane_no": vector | {"not": {"const": [0, 0, 0]}},
                "clear_inner": {"type": "boolean", "default": False},
                "clear_outer": {"type": "boolean", "default": False},
                "region": _region_schema(),
            },
            ["plane_co", "plane_no"],
        ),
        "bridge_boundaries": (
            {
                "loop_a": loop,
                "loop_b": loop,
                "twist_offset": {"type": "integer", "default": 0},
            },
            ["loop_a", "loop_b"],
        ),
        "stitch_boundaries": (
            {
                "loop_a": loop,
                "loop_b": loop,
                "twist_offset": {"type": "integer", "default": 0},
                "max_distance": positive,
            },
            ["loop_a", "loop_b", "max_distance"],
        ),
        "fill_patch": (
            {
                "loop": loop,
                "fair_iterations": {
                    "type": "integer",
                    "minimum": 0,
                    "maximum": 20,
                    "default": 0,
                },
            },
            ["loop"],
        ),
        "remesh_region": (
            {
                "region": _region_schema(),
                "target_edge_length": positive,
                "max_edge_edits": {
                    "type": "integer",
                    "minimum": 0,
                    "maximum": 128,
                    "default": 0,
                    "description": "Maximum additional planar interior edge collapses and quality-improving flips after refinement. Zero preserves the previous behavior.",
                },
                "iterations": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 5,
                    "default": 1,
                },
                "preserve_boundary": {"type": "boolean", "default": True},
                "preserve_sharp_angle": {
                    "type": "number",
                    "exclusiveMinimum": 0,
                    "maximum": 180,
                    "default": 45,
                },
                "project": {"type": "boolean", "default": True},
            },
            ["region", "target_edge_length"],
        ),
        "project_to_reference": (
            {
                "region": _region_schema(),
                "reference_path": {
                    "type": "string",
                    "minLength": 1,
                    "description": "Absolute path to an existing .npz reference triangle snapshot.",
                },
                "max_distance": positive,
                "blend": {
                    "type": "number",
                    "exclusiveMinimum": 0,
                    "maximum": 1,
                    "default": 1,
                },
            },
            ["region", "reference_path", "max_distance"],
        ),
        "repair_thin_walls": (
            {
                "region": _region_schema(),
                "min_thickness": positive,
                "max_displacement": positive,
            },
            ["region", "min_thickness", "max_displacement"],
        ),
        "cut_intersections": (
            {
                "tolerance": positive
                | {
                    "default": 1e-8,
                    "description": "Positive length tolerance relative to the input bounding-box diagonal.",
                },
                "max_pairs": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 1000,
                    "default": 100,
                },
                "max_tests": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 2_000_000,
                    "default": 200_000,
                },
            },
            [],
        ),
    }
    result = {
        name: {
            "type": "object",
            "properties": properties,
            "required": required,
            "additionalProperties": False,
        }
        for name, (properties, required) in definitions.items()
    }
    result["bisect_plane"]["not"] = {
        "properties": {"clear_inner": {"const": True}, "clear_outer": {"const": True}},
        "required": ["clear_inner", "clear_outer"],
    }
    return result


_ADVANCED_SCHEMAS = _advanced_schemas()


def _validate_parameter(value, schema, name):
    """Validate the finite JSON parameter types used by the advanced actions."""
    kind = schema["type"]
    if kind == "integer":
        if type(value) is not int:
            raise ValueError(f"{name} must be an integer")
    elif kind == "number":
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"{name} must be a finite number")
        try:
            finite = math.isfinite(value)
        except OverflowError:
            finite = False
        if not finite:
            raise ValueError(f"{name} must be a finite number")
    elif kind == "boolean":
        if type(value) is not bool:
            raise ValueError(f"{name} must be boolean")
    elif kind == "string":
        if not isinstance(value, str):
            raise ValueError(f"{name} must be a string")
        if len(value) < schema.get("minLength", 0):
            raise ValueError(f"{name} must not be empty")
    elif kind == "array":
        if not isinstance(value, list):
            raise ValueError(f"{name} must be an array")
        if len(value) < schema.get("minItems", 0) or len(value) > schema.get(
            "maxItems", len(value)
        ):
            raise ValueError(f"{name} has an invalid number of items")
        for index, item in enumerate(value):
            _validate_parameter(item, schema["items"], f"{name}[{index}]")
        if schema.get("uniqueItems") and len(value) != len(set(value)):
            raise ValueError(f"{name} must contain unique indices")
    elif kind == "object":
        if not isinstance(value, dict):
            raise ValueError(f"{name} must be an object")
        if any(not isinstance(key, str) for key in value):
            raise ValueError(f"{name} field names must be strings")
        missing = set(schema.get("required", ())) - set(value)
        if missing:
            raise ValueError(f"{name} requires {sorted(missing)}")
        extra = set(value) - set(schema["properties"])
        if extra:
            raise ValueError(f"unsupported fields for {name}: {sorted(extra)}")
        for key, item in value.items():
            _validate_parameter(item, schema["properties"][key], f"{name}.{key}")
        if "oneOf" in schema:
            matched = sum(
                all(key in value for key in branch["required"])
                for branch in schema["oneOf"]
            )
            if matched != 1:
                raise ValueError(f"{name} requires exactly one region selector")
    else:
        raise ValueError(f"unsupported parameter type: {kind}")
    if kind in ("integer", "number"):
        if "minimum" in schema and value < schema["minimum"]:
            raise ValueError(f"{name} must be at least {schema['minimum']}")
        if "exclusiveMinimum" in schema and value <= schema["exclusiveMinimum"]:
            raise ValueError(f"{name} must exceed {schema['exclusiveMinimum']}")
        if "maximum" in schema and value > schema["maximum"]:
            raise ValueError(f"{name} must not exceed {schema['maximum']}")


def _validate_advanced(operation, parameters):
    _validate_parameter(parameters, _ADVANCED_SCHEMAS[operation], operation)
    region = parameters.get("region")
    if region and "bounds" in region:
        bounds = region["bounds"]
        if any(a > b for a, b in zip(bounds["min"], bounds["max"])):
            raise ValueError("region bounds min must not exceed max")
    if operation == "bisect_plane" and not any(parameters["plane_no"]):
        raise ValueError("plane_no must be non-zero")
    if (
        operation == "bisect_plane"
        and parameters.get("clear_inner", False)
        and parameters.get("clear_outer", False)
    ):
        raise ValueError("clear_inner and clear_outer cannot both be true")
    if operation in ("bridge_boundaries", "stitch_boundaries"):
        first, second = parameters["loop_a"], parameters["loop_b"]
        if len(first) != len(second):
            raise ValueError("loop_a and loop_b must have the same number of vertices")
        if set(first) & set(second):
            raise ValueError("loop_a and loop_b must be disjoint")
    if operation == "project_to_reference":
        value = parameters["reference_path"]
        path = Path(value)
        if "\x00" in value or not path.is_absolute() or path.suffix.lower() != ".npz":
            raise ValueError("reference_path must be an absolute .npz path")
    return deepcopy(parameters)


def operation_specs(backend):
    """Actual backend parameters rather than a union of unusable controls."""
    result = {}
    for name in backend.supported_actions:
        spec = deepcopy(OPERATIONS[name])
        properties = {}
        controls = spec["parameters"]
        if name in _ADVANCED_SCHEMAS:
            spec["parameters"] = deepcopy(_ADVANCED_SCHEMAS[name])
            result[name] = spec
            continue
        if backend.name == "numpy" and name != "orient":
            controls = {"distance": "number"} if name == "clean" else {}
        elif backend.name == "native":
            if name == "fix_self_intersections":
                controls = {}
            elif name == "voxel_remesh":
                controls = {"max_voxel_num": "integer"}
            elif name == "fill_holes":
                controls = {"max_edges": "integer"}
            controls = controls | {
                "num_threads": "integer",
                "component_strategy": "string",
            }
        for key, kind in controls.items():
            item = {"type": kind}
            if kind in ("number", "integer") and key != "offset":
                item["minimum"] = 0
            if key == "distance" and name == "clean":
                item["const"] = 0
            if key == "max_edges" and backend.name == "native":
                item["const"] = 0
            if key == "shell_mode":
                from .orientation import SHELL_MODES

                item.update(enum=list(SHELL_MODES), default="preserve_nested")
            if key == "component_strategy":
                item["enum"] = ["area", "count"]
            if key == "strategy":
                item["enum"] = ["split"]
            if key in (
                "num_threads",
                "max_rounds",
                "iterations",
                "max_voxel_num",
                "target_faces",
            ):
                item["minimum"] = 1
                item["maximum"] = {
                    "num_threads": 32,
                    "max_voxel_num": 100_000_000,
                    "target_faces": 8_000_000,
                }.get(key, 100)
            if key in ("strength", "ratio"):
                item = {"type": "number", "exclusiveMinimum": 0, "maximum": 1}
            if key in ("voxel_size", "length_threshold", "thickness"):
                item = {"type": "number", "exclusiveMinimum": 0}
            if key == "offset":
                item = {"type": "number", "minimum": -1, "maximum": 1}
            if key == "region":
                item = _region_schema()
            if key == "component_indices":
                item = {
                    "type": "array",
                    "items": {"type": "integer", "minimum": 0},
                    "minItems": 1,
                    "uniqueItems": True,
                }
            properties[key] = item
        spec["parameters"] = {
            "type": "object",
            "properties": properties,
            "additionalProperties": False,
        }
        required = {
            "weld_vertices": ["distance"],
            "dissolve_degenerate": ["distance"],
            "smooth_region": ["region"],
            "solidify": ["thickness"],
            "remove_components": ["component_indices"],
        }.get(name, [])
        if backend.name == "blender" and name == "voxel_remesh":
            required = ["voxel_size"]
        if required:
            spec["parameters"]["required"] = required
        if name == "decimate":
            spec["parameters"]["oneOf"] = [
                {"required": ["ratio"]},
                {"required": ["target_faces"]},
            ]
        result[name] = spec
    return result


def validate_operation(operation, parameters):
    if not isinstance(operation, str) or operation not in OPERATIONS:
        raise ValueError(f"unknown operation: {operation!r}")
    if parameters is None:
        parameters = {}
    if not isinstance(parameters, dict):
        raise ValueError("operation parameters must be an object")
    if operation in _ADVANCED_SCHEMAS:
        return _validate_advanced(operation, parameters)
    allowed = OPERATIONS[operation]["parameters"] | {
        "num_threads": "integer",
        "component_strategy": "string",
    }
    extra = set(parameters) - set(allowed)
    if extra:
        raise ValueError(f"unsupported parameters for {operation}: {sorted(extra)}")
    for key, value in parameters.items():
        kind = allowed[key]
        if kind == "integer" and (type(value) is not int or value < 0):
            raise ValueError(f"{key} must be a non-negative integer")
        if kind == "number" and (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
            or key != "offset"
            and value < 0
        ):
            raise ValueError(f"{key} must be a finite number in the allowed range")
        if kind == "object" and not isinstance(value, dict):
            raise ValueError(f"{key} must be an object")
        if kind == "array" and (
            not isinstance(value, list)
            or not value
            or any(type(i) is not int or i < 0 for i in value)
            or len(value) != len(set(value))
        ):
            raise ValueError(
                f"{key} must be a non-empty list of unique non-negative integers"
            )
        if kind == "string" and not isinstance(value, str):
            raise ValueError(f"{key} must be a string")
        if key == "shell_mode":
            from .orientation import SHELL_MODES

            if value not in SHELL_MODES:
                raise ValueError(f"shell_mode must be one of {SHELL_MODES}")
        if key == "component_strategy" and value not in ("area", "count"):
            raise ValueError("component_strategy must be area or count")
        if key == "strategy" and value != "split":
            raise ValueError("strategy must be split")
        if key in ("voxel_size", "length_threshold", "thickness") and value <= 0:
            raise ValueError(f"{key} must be positive")
        if key == "num_threads" and not 1 <= value <= 32:
            raise ValueError("num_threads must be between 1 and 32")
        if key in ("iterations", "max_rounds") and not 1 <= value <= 100:
            raise ValueError(f"{key} must be between 1 and 100")
        if key == "max_voxel_num" and not 1 <= value <= 100_000_000:
            raise ValueError("max_voxel_num must be between 1 and 100000000")
        if key == "target_faces" and not 1 <= value <= 8_000_000:
            raise ValueError("target_faces must be between 1 and 8000000")
        if key in ("strength", "ratio") and not 0 < value <= 1:
            raise ValueError(f"{key} must be in (0, 1]")
        if key == "offset" and not -1 <= value <= 1:
            raise ValueError("offset must be in [-1, 1]")
    required = {
        "weld_vertices": ["distance"],
        "dissolve_degenerate": ["distance"],
        "smooth_region": ["region"],
        "solidify": ["thickness"],
        "remove_components": ["component_indices"],
    }.get(operation, [])
    if any(key not in parameters for key in required):
        raise ValueError(f"{operation} requires {required}")
    if operation == "weld_vertices" and parameters["distance"] <= 0:
        raise ValueError("weld_vertices distance must be positive")
    if operation == "decimate" and (
        ("ratio" in parameters) == ("target_faces" in parameters)
    ):
        raise ValueError("decimate requires exactly one of ratio or target_faces")
    return deepcopy(parameters)
