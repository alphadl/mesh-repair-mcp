"""Catalog of agent tools and their JSON argument contracts.

Transport adapters project these definitions into their own wire formats.
Geometry operation support is negotiated separately with each engine.
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from enum import Enum
from typing import Any


class ToolFamily(str, Enum):
    """Group tools by the work a caller wants to perform."""

    INSPECTION = "inspection"
    REPAIR = "repair"
    OBSERVATION = "observation"
    WORKSPACE = "workspace"
    VALIDATION = "validation"
    BLENDER = "blender"
    MODELING = "modeling"


@dataclass(frozen=True)
class ToolSpec:
    """A discovery result. The caller owns its JSON Schema dictionary."""

    name: str
    family: ToolFamily
    description: str
    parameters: dict[str, Any]
    requires_code_execution: bool = False

    def as_function(self) -> dict[str, Any]:
        """Render the legacy function-tool envelope used by Python and JSONL."""
        return {
            "name": self.name,
            "description": self.description,
            "parameters": deepcopy(self.parameters),
        }


_FAMILIES = {
    "mesh_check": ToolFamily.VALIDATION,
    "mesh_glb_audit": ToolFamily.INSPECTION,
    "mesh_fix": ToolFamily.REPAIR,
    "mesh_auto_repair": ToolFamily.REPAIR,
    "mesh_deliver": ToolFamily.WORKSPACE,
    "mesh_inspect": ToolFamily.INSPECTION,
    "mesh_repair": ToolFamily.REPAIR,
    "mesh_capabilities": ToolFamily.INSPECTION,
    "mesh_session_open": ToolFamily.WORKSPACE,
    "mesh_session_inspect": ToolFamily.INSPECTION,
    "mesh_apply": ToolFamily.REPAIR,
    "mesh_branch": ToolFamily.WORKSPACE,
    "mesh_restore": ToolFamily.WORKSPACE,
    "mesh_set_backend": ToolFamily.WORKSPACE,
    "mesh_compare": ToolFamily.VALIDATION,
    "mesh_observe": ToolFamily.OBSERVATION,
    "mesh_explore": ToolFamily.REPAIR,
    "mesh_export": ToolFamily.WORKSPACE,
    "mesh_sessions_list": ToolFamily.WORKSPACE,
    "mesh_export_trajectory": ToolFamily.WORKSPACE,
    "mesh_review": ToolFamily.VALIDATION,
    "blender_scene_info": ToolFamily.INSPECTION,
    "blender_audit_attributes": ToolFamily.INSPECTION,
    "blender_live_result": ToolFamily.BLENDER,
    "blender_open_object": ToolFamily.BLENDER,
    "blender_import_asset": ToolFamily.BLENDER,
    "blender_apply_candidate": ToolFamily.BLENDER,
    "blender_inspect_interactions": ToolFamily.INSPECTION,
    "blender_combine_objects": ToolFamily.BLENDER,
    "mesh_benchmark": ToolFamily.VALIDATION,
    "mesh_read_build": ToolFamily.MODELING,
    "mesh_builds_list": ToolFamily.MODELING,
    "mesh_build_from_code": ToolFamily.MODELING,
    "mesh_apply_batch": ToolFamily.REPAIR,
    "mesh_operation_status": ToolFamily.WORKSPACE,
    "mesh_elements": ToolFamily.INSPECTION,
    "mesh_verify": ToolFamily.VALIDATION,
    "mesh_finalize": ToolFamily.VALIDATION,
    "blender_transfer_attributes": ToolFamily.BLENDER,
}


def family_for_tool(name: str) -> ToolFamily:
    """Identify a built-in tool by its stable wire name."""
    return _FAMILIES[name]


def list_tools(
    family: ToolFamily | str | None = None, *, allow_code_execution: bool = False
) -> tuple[ToolSpec, ...]:
    """Discover enabled tools and their independent JSON argument schemas."""
    from .agent_tools import list_agent_tools

    selected = None if family is None else ToolFamily(family)
    specs = []
    for definition in list_agent_tools(allow_code_execution=allow_code_execution):
        name = definition["name"]
        tool_family = family_for_tool(name)
        if selected is None or selected == tool_family:
            specs.append(
                ToolSpec(
                    name,
                    tool_family,
                    definition["description"],
                    definition["parameters"],
                    name == "mesh_build_from_code",
                )
            )
    return tuple(specs)


def get_tool(name: str, *, allow_code_execution: bool = False) -> ToolSpec:
    """Look up one enabled tool."""
    for spec in list_tools(allow_code_execution=allow_code_execution):
        if spec.name == name:
            return spec
    raise ValueError("unknown or disabled agent tool")
