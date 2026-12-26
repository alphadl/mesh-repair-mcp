"""Framework-neutral function tools: explicit JSON arguments, no generated code.

Use dispatch_tool(request) from any LLM framework. The CLI's ``serve`` command
adds per-request process isolation; direct Python calls remain in-process.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any

from . import BackendUnavailable, RepairPolicy, RepairSession
from .dependencies import dependency_report
from .errors import recovery_fields
from .io import AssetIOError, load_mesh, staged_mesh

_PROFILES = ("surface", "solid", "aigc")
_BACKENDS = ("auto", "numpy", "blender", "native")


def _choice(value: Any, choices: tuple[str, ...], name: str) -> str:
    if not isinstance(value, str) or value not in choices:
        raise ValueError(f"{name} must be one of {', '.join(choices)}")
    return value


def _boolean(value: Any, name: str) -> bool:
    if not isinstance(value, bool):
        raise ValueError(f"{name} must be boolean")
    return value


def inspect_mesh(input_path: str, *, backend: str = "auto") -> dict[str, Any]:
    """Inspect a geometry view; never changes the source or exports attributes."""
    _choice(backend, _BACKENDS, "backend")
    mesh = load_mesh(input_path, geometry_only=True)
    session = RepairSession(mesh, backend=backend)
    return {
        "input_path": str(Path(input_path).expanduser().resolve()),
        "metadata": mesh.metadata,
        "diagnostics": session.inspect(),
    }


def repair_mesh(
    input_path: str,
    output_path: str,
    *,
    backend: str = "auto",
    profile: str = "surface",
    policy: RepairPolicy | dict[str, Any] | None = None,
    operations: list[dict[str, Any]] | None = None,
    geometry_only: bool = False,
    overwrite: bool = False,
    checkpoint_dir: str | None = None,
) -> dict[str, Any]:
    """Repair a local asset, returning the accepted candidate and full feedback.

    ``needs_review`` candidates may be exported, but are never labelled certified.
    Failed jobs do not write a candidate. Original files are never overwritten.
    """
    _choice(backend, _BACKENDS, "backend")
    _choice(profile, _PROFILES, "profile")
    _boolean(geometry_only, "geometry_only")
    _boolean(overwrite, "overwrite")
    if policy is None:
        selected_policy = RepairPolicy.for_profile(profile, geometry_only=geometry_only)
    elif isinstance(policy, dict):
        overrides = dict(policy)
        selected_profile = overrides.pop("profile", profile)
        _choice(selected_profile, _PROFILES, "policy.profile")
        if geometry_only:
            overrides["geometry_only"] = True
        selected_policy = RepairPolicy.for_profile(selected_profile, **overrides)
    elif isinstance(policy, RepairPolicy):
        selected_policy = (
            replace(policy, geometry_only=True) if geometry_only else policy
        )
    else:
        raise ValueError("policy must be a RepairPolicy or JSON object")
    if checkpoint_dir is not None and (
        not isinstance(checkpoint_dir, str) or not checkpoint_dir
    ):
        raise ValueError("checkpoint_dir must be a non-empty path string")
    source = Path(input_path).expanduser().resolve()
    target = Path(output_path).expanduser().resolve()
    if source == target:
        raise AssetIOError("Output must differ from input")
    if target.exists() and not overwrite:
        raise AssetIOError(
            "Output already exists; choose a new path or set overwrite=True"
        )
    if operations is not None:
        if not isinstance(operations, list) or len(operations) > min(
            100, selected_policy.max_steps
        ):
            raise ValueError(
                "operations must be a list within the policy max_steps budget"
            )
        for action in operations:
            if (
                not isinstance(action, dict)
                or set(action) - {"operation", "parameters"}
                or not isinstance(action.get("operation"), str)
                or not isinstance(action.get("parameters", {}), dict)
            ):
                raise ValueError(
                    "Each operation must contain an operation name and optional parameters object"
                )
            from .operations import validate_operation

            validate_operation(action["operation"], action.get("parameters", {}))
    mesh = load_mesh(source, geometry_only=selected_policy.geometry_only)
    kwargs = {"backend": backend, "policy": selected_policy}
    if checkpoint_dir is not None:
        kwargs["checkpoint_dir"] = checkpoint_dir
    session = RepairSession(mesh, **kwargs)
    if operations is None:
        result = session.repair()
    else:
        for action in operations:
            event = session.apply(action["operation"], action.get("parameters", {}))
            if event.get("status") in {"error", "rejected"}:
                break
        result = session.result()
    report = result.to_dict()
    output = None
    if report.get("status") != "failed":
        with staged_mesh(result.mesh, target, overwrite=overwrite) as (path, decoded):
            if decoded is not None:
                from .acceptance import verify_stl_readback

                readback = verify_stl_readback(
                    decoded,
                    report["status"],
                    {"require_closed": selected_policy.require_closed},
                )
                if readback["status"] != report["status"]:
                    report["review_reasons"].append("STL readback requires review")
                report.update(status=readback["status"], readback=readback)
            output = str(path)
    return {"input_path": str(source), "output_path": output, **report}


def capabilities(*, backend: str = "auto") -> dict[str, Any]:
    from .backends import get_backend
    from .operations import operation_specs

    chosen = get_backend(_choice(backend, _BACKENDS, "backend"))
    return {
        "backend": chosen.name,
        "operations": operation_specs(chosen),
        "execution": "In-process Python; use CLI serve for subprocess isolation",
        **dependency_report(chosen.name),
        "blender": "Use mesh_repair_advanced.adapters.blender for live objects and .blend files",
    }


def list_repair_tools() -> list[dict[str, Any]]:
    """JSON-schema tool descriptions; adapters may wrap in their provider format."""
    string_path = {"type": "string", "minLength": 1}
    backend = {"type": "string", "enum": list(_BACKENDS), "default": "auto"}
    policy = {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "profile": {"type": "string", "enum": list(_PROFILES)},
            **{
                name: {"type": "boolean"}
                for name in (
                    "require_closed",
                    "allow_fill_holes",
                    "allow_voxel_remesh",
                    "allow_component_removal",
                    "allow_union",
                    "geometry_only",
                    "allow_shape_edit",
                    "allow_topology_change",
                    "allow_solidify",
                    "allow_decimation",
                )
            },
            "protected_vertices": {
                "type": "array",
                "items": {"type": "integer", "minimum": 0},
            },
            "max_steps": {"type": "integer", "minimum": 1, "maximum": 100},
            "max_displacement_ratio": {"type": "number", "minimum": 0},
            "max_faces_ratio": {"type": "number", "minimum": 1},
            "max_vertices": {"type": "integer", "minimum": 1},
            "max_faces": {"type": "integer", "minimum": 1},
        },
    }
    return [
        {
            "name": "mesh_inspect",
            "description": "Diagnose a local file with a selected backend without opening a session. Use mesh_check for drawing tolerances. Unknown checks remain unknown.",
            "parameters": {
                "type": "object",
                "properties": {"input_path": string_path, "backend": backend},
                "required": ["input_path"],
                "additionalProperties": False,
            },
        },
        {
            "name": "mesh_repair",
            "description": "Run a policy or named operations on a file with a chosen backend and distinct output. May save a needs_review candidate. Use mesh_auto_repair for a conservative verified copy with reports.",
            "parameters": {
                "type": "object",
                "properties": {
                    "input_path": string_path,
                    "output_path": string_path,
                    "backend": backend,
                    "profile": {
                        "type": "string",
                        "enum": list(_PROFILES),
                        "default": "surface",
                    },
                    "policy": policy,
                    "geometry_only": {"type": "boolean", "default": False},
                    "overwrite": {"type": "boolean", "default": False},
                    "checkpoint_dir": string_path,
                    "operations": {
                        "type": "array",
                        "maxItems": 100,
                        "items": {
                            "type": "object",
                            "properties": {
                                "operation": {"type": "string", "minLength": 1},
                                "parameters": {"type": "object"},
                            },
                            "required": ["operation"],
                            "additionalProperties": False,
                        },
                    },
                },
                "required": ["input_path", "output_path"],
                "additionalProperties": False,
            },
        },
        {
            "name": "mesh_capabilities",
            "description": "List installed input/output formats, tool-specific readers, optional dependencies, intersection check and backend operations.",
            "parameters": {
                "type": "object",
                "properties": {"backend": backend},
                "additionalProperties": False,
            },
        },
    ]


_HANDLERS = {
    "mesh_inspect": inspect_mesh,
    "mesh_repair": repair_mesh,
    "mesh_capabilities": capabilities,
}


def dispatch_tool(request: Any) -> dict[str, Any]:
    """Dispatch one strict function-tool request into a JSON-compatible envelope."""
    request_id = request.get("id") if isinstance(request, dict) else None
    try:
        if not isinstance(request, dict) or set(request) - {"id", "name", "arguments"}:
            raise ValueError("Request must contain only id, name and arguments")
        if request_id is not None and not isinstance(request_id, (str, int)):
            raise ValueError("id must be a string or integer")
        name = request.get("name")
        if not isinstance(name, str) or name not in _HANDLERS:
            raise ValueError(
                "Unknown tool name; use mesh_inspect, mesh_repair or mesh_capabilities"
            )
        args = request.get("arguments", {})
        if not isinstance(args, dict):
            raise ValueError("arguments must be a JSON object")
        from .arguments import validate_arguments

        definition = next(tool for tool in list_repair_tools() if tool["name"] == name)
        validate_arguments(args, definition["parameters"])
        result = _HANDLERS[name](**args)
        if isinstance(result, dict) and result.get("status") == "failed":
            return {
                "id": request_id,
                "ok": False,
                "error": {
                    "code": "repair_failed",
                    "message": "Requested repair action failed or was rejected; no output asset was written",
                    "details": result,
                },
            }
        return {"id": request_id, "ok": True, "result": result}
    except Exception as exc:
        code = getattr(exc, "code", None) or (
            "backend_unavailable"
            if isinstance(exc, BackendUnavailable)
            else "invalid_request"
            if isinstance(exc, (TypeError, ValueError))
            else "execution_error"
        )
        return {
            "id": request_id if isinstance(request_id, (str, int)) else None,
            "ok": False,
            "error": {"code": str(code), "message": str(exc), **recovery_fields(exc)},
        }
