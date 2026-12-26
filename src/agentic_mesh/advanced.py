"""Expose persistent repair sessions beside the compact proposal workflow."""

from pathlib import Path

from mesh_repair_advanced.agent_tools import list_agent_tools
from mesh_repair_advanced.mcp_server import MCPServer

# The public workbench and the older file/session APIs each own these names.
PUBLIC_NAMES = {
    "mesh_inspect": "mesh_file_inspect",
    "mesh_export": "mesh_session_export",
}

FAMILIES = {
    "auto": ("mesh_auto_repair",),
    "cad": ("mesh_check", "mesh_fix", "mesh_deliver"),
    "diagnostics": (
        "mesh_inspect",
        "mesh_glb_audit",
        "mesh_capabilities",
        "mesh_session_inspect",
        "mesh_elements",
    ),
    "repair": (
        "mesh_repair",
        "mesh_apply",
        "mesh_apply_batch",
        "mesh_set_backend",
        "mesh_explore",
    ),
    "workspace": (
        "mesh_session_open",
        "mesh_branch",
        "mesh_restore",
        "mesh_sessions_list",
        "mesh_operation_status",
    ),
    "validation": (
        "mesh_verify",
        "mesh_finalize",
        "mesh_compare",
        "mesh_observe",
        "mesh_review",
        "mesh_benchmark",
    ),
    "delivery": ("mesh_export", "mesh_export_trajectory"),
    "blender": (
        "blender_scene_info",
        "blender_live_result",
        "blender_open_object",
        "blender_import_asset",
        "blender_apply_candidate",
        "blender_inspect_interactions",
        "blender_combine_objects",
        "blender_transfer_attributes",
        "blender_audit_attributes",
    ),
    "builds": ("mesh_read_build", "mesh_builds_list", "mesh_build_from_code"),
}
_FAMILY = {name: family for family, names in FAMILIES.items() for name in names}
GLB_TOOLS = frozenset(("mesh_glb_audit",))
AUTO_TOOLS = frozenset(("mesh_check", "mesh_auto_repair"))
CAD_TOOLS = frozenset((*FAMILIES["cad"], "mesh_compare"))
CORE_TOOLS = CAD_TOOLS | AUTO_TOOLS


def suggest_cleanup(report, arguments, *, cad):
    """Attach a possible follow-up to a read-only check, never execute it."""
    topology = report.get("topology")
    if not topology or report["status"] == "ready" or report["unknown_checks"]:
        return
    # Neither repair workflow can carry an independent reference. OBJ checks
    # may also accept attributed meshes outside the plain cleanup reader.
    source = Path(report["input_path"])
    if source.suffix.lower() not in {".stl", ".npz"} or "reference_path" in arguments:
        return
    # Use the writer's path policy, including macOS system aliases. Never
    # suggest a write beside a symlink target by returning its resolved path.
    from mesh_repair_advanced.auto_repair import _local_path

    try:
        if _local_path(arguments["input_path"]) != source:
            return
    except (OSError, ValueError, RuntimeError):
        return
    if cad and "plan_id" in report:
        return
    # Duplicate triangles can also trip the intersection check. Never propose
    # cleaning arbitrary intersections, holes or failed design constraints.
    allowed = {"topology"}
    if topology["duplicate_faces"]:
        allowed.add("self_intersections")
    if set(report["failed_checks"]) - allowed:
        return
    if not (
        topology["duplicate_faces"]
        or topology["degenerate_faces"]
        or topology["inward_components"]
        or topology["winding_consistent"] is False
    ):
        return

    args = dict(arguments, input_path=str(source), profile=arguments.get("profile", "solid"))
    if "plan_id" in report:
        args["expected_plan_id"] = report["plan_id"]
    name = "mesh_fix" if cad else "mesh_auto_repair"
    report["repair_option"] = {"name": name, "arguments": args}
    guidance = (
        "Review the staged candidate. Use mesh_deliver only if ready."
        if cad else
        "It writes a fresh report directory. Use output_path only if status=ready "
        "and export_verified=true. Otherwise review the remaining checks."
    )
    report["next_step"] = (
        f"If repair is authorized, try {name} with repair_option.arguments for "
        f"duplicate/degenerate face cleanup and winding correction. {guidance}"
    )


def catalog(allow_code_execution=False):
    """Derive the unified catalog from the dispatcher's live schemas."""
    tools = [
        {
            "name": PUBLIC_NAMES.get(spec["name"], spec["name"]),
            "description": spec["description"],
            "inputSchema": spec["parameters"],
            "_meta": {"agentic-mesh/family": _FAMILY[spec["name"]]},
        }
        for spec in list_agent_tools(allow_code_execution=allow_code_execution)
    ]
    for tool in tools:
        if tool["name"] == "mesh_check":
            tool["annotations"] = {"readOnlyHint": True, "idempotentHint": True}
        elif tool["name"] in {
            "mesh_auto_repair",
            "mesh_glb_audit",
            "mesh_fix",
            "mesh_compare",
            "mesh_deliver",
        }:
            # Comparison records fresh delivery evidence for mesh_fix branches.
            tool["annotations"] = {
                "readOnlyHint": False,
                "destructiveHint": False,
                "idempotentHint": False,
                "openWorldHint": False,
            }
    return tools


class AdvancedSession:
    """Adapt only tool names. The original dispatcher owns validation and execution."""

    def __init__(self, root: Path, **options):
        self.server = MCPServer(workspace_root=root, **options)
        self.names = {
            PUBLIC_NAMES.get(tool["name"], tool["name"]): tool["name"]
            for tool in self.server.list_tools()
        }

    def call(self, params: dict) -> dict:
        return self.server.call_tool(
            {**params, "name": self.names[params["name"]]}, version="2025-06-18"
        )
