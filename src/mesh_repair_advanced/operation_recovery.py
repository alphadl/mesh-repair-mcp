"""Durable, workspace-scoped receipts for single and batched geometry edits."""

from __future__ import annotations

import hashlib
import json
import re
import time


def _path(workspace, operation_id):
    if not isinstance(operation_id, str) or not re.fullmatch(
        r"[0-9a-f]{32}", operation_id
    ):
        raise ValueError("operation_id must be 32 lowercase hexadecimal characters")
    return workspace.root / "operations" / (operation_id + ".json")


def operation_status(workspace, operation_id):
    """The committed version marker is authoritative even after a worker exits."""
    path = _path(workspace, operation_id)
    try:
        receipt = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"operation_id": operation_id, "status": "unknown"}
    # A staged reply is only deliverable if its exact version was committed.
    reply = receipt.pop("reply", None)
    if reply is not None:
        manifest = workspace._read(receipt["session_id"])
        version = reply["version"]
        if version < len(manifest["versions"]):
            marker = manifest["versions"][version]["details"].get("operation_id")
            if marker == operation_id:
                return {**receipt, "status": "completed", "result": reply}
    return {**receipt, "status": "pending"}


class EditReceipt:
    """Writers reserve and stage receipts under the existing workspace lock."""

    def __init__(self, workspace, operation_id, method, arguments):
        self.workspace = workspace
        self.path = _path(workspace, operation_id)
        payload = json.dumps(
            {"method": method, "arguments": arguments},
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode()
        self.record = {
            "operation_id": operation_id,
            "session_id": arguments["session_id"],
            "method": method,
            "request_sha256": hashlib.sha256(payload).hexdigest(),
        }

    def replay(self):
        status = operation_status(self.workspace, self.record["operation_id"])
        if status["status"] == "unknown":
            return None
        if status["request_sha256"] != self.record["request_sha256"]:
            raise ValueError("operation_id already belongs to a different request")
        if status["status"] == "pending":
            raise ValueError(
                "Operation pending or interrupted; check mesh_operation_status"
            )
        return status["result"]

    def reserve(self, base_version):
        from .workspace import _json_write

        self.record.update(base_version=base_version, started_unix=time.time())
        _json_write(self.path, self.record)

    def stage(self, reply):
        from .workspace import _json_write

        # The Python SDK may contain tuples in policy data. Return the same
        # JSON representation on the first call and after a process restart.
        payload = json.loads(json.dumps(reply, allow_nan=False))
        _json_write(self.path, {**self.record, "reply": payload})
        return payload
