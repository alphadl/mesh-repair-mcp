"""Validate the subset of JSON Schema used by agent tool argument contracts."""

from __future__ import annotations

import math
import re
from typing import Any

_TYPES = {
    "object": dict,
    "array": list,
    "string": str,
    "boolean": bool,
    "integer": int,
    "number": (int, float),
}


def validate_arguments(
    value: Any, schema: dict[str, Any], label: str = "arguments"
) -> None:
    """Raise ValueError with the offending argument path on contract violations."""
    kind = schema.get("type")
    if kind is None:
        return
    if not isinstance(value, _TYPES[kind]) or (
        kind in {"integer", "number"} and isinstance(value, bool)
    ):
        raise ValueError(f"{label} must be {kind}")
    if "enum" in schema and value not in schema["enum"]:
        raise ValueError(f"{label} must be one of {schema['enum']}")

    if kind == "object":
        properties = schema.get("properties", {})
        if schema.get("additionalProperties") is False:
            unknown = set(value) - properties.keys()
            if unknown:
                raise ValueError(f"{label} contains unknown fields: {sorted(unknown)}")
        missing = set(schema.get("required", ())) - value.keys()
        if missing:
            raise ValueError(f"{label} has missing required fields: {sorted(missing)}")
        for key in properties.keys() & value.keys():
            validate_arguments(value[key], properties[key], f"{label}.{key}")

    if kind == "array":
        if (
            not schema.get("minItems", 0)
            <= len(value)
            <= schema.get("maxItems", 1000000)
        ):
            raise ValueError(f"{label} has invalid length")
        for index, item in enumerate(value):
            validate_arguments(item, schema.get("items", {}), f"{label}[{index}]")

    if kind == "string":
        if (
            not schema.get("minLength", 0)
            <= len(value)
            <= schema.get("maxLength", 1048576)
        ):
            raise ValueError(f"{label} has invalid length")
        if "pattern" in schema and not re.fullmatch(schema["pattern"], value):
            raise ValueError(f"{label} has invalid format")

    if kind in {"integer", "number"}:
        if isinstance(value, float) and not math.isfinite(value):
            raise ValueError(f"{label} must be finite")
        if value < schema.get("minimum", -math.inf) or value > schema.get(
            "maximum", math.inf
        ):
            raise ValueError(f"{label} is out of range")
