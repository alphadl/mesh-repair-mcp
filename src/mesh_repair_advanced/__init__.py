"""Source-agnostic mesh diagnostics, constrained repair and agent tool calls."""

from .models import BackendUnavailable, MeshData, RepairPolicy, RepairResult
from .core import RepairSession
from .registry import ToolFamily, ToolSpec, get_tool, list_tools

__all__ = [
    "BackendUnavailable",
    "MeshData",
    "RepairPolicy",
    "RepairResult",
    "RepairSession",
    "ToolFamily",
    "ToolSpec",
    "get_tool",
    "list_tools",
]
__version__ = "0.10.0"
