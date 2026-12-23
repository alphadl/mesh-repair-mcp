"""Typed recovery information shared by local tools and isolated workers."""

from copy import deepcopy


class RecoveryError(ValueError):
    """An unsuccessful operation with a stable code and a bounded next step.

    ``retryable`` means the same request may be retried after the stated wait;
    it never grants permission to bypass delivery or version checks.
    """

    code = "tool_error"

    def __init__(self, message, *, code=None, retryable=False, next_step=None, details=None):
        super().__init__(message)
        if code is not None:
            self.code = code
        self.retryable = retryable
        self.next_step = next_step
        self.details = deepcopy(details or {})


class StaleVersionError(RecoveryError):
    code = "stale_version"

    def __init__(self, expected, current, session_id, message="session version changed"):
        super().__init__(
            message,
            next_step="Read the current session evidence and compare again before retrying with the observed version.",
            details={"expected_version": expected, "current_version": current, "session_id": session_id},
        )


class WorkspaceBusyError(RecoveryError, RuntimeError):
    code = "workspace_busy"

    def __init__(self):
        super().__init__(
            "Workspace is busy; retry after the active operation",
            retryable=True,
            next_step="Wait for the active workspace operation, then retry with bounded backoff. Do not remove the lock file.",
        )


class DeliveryReviewError(RecoveryError):
    code = "delivery_needs_review"

    def __init__(self, *, session_id, version, reasons, stage="candidate", checks=None):
        checks = checks or {}
        unknown = [name for name, value in checks.items()
                   if (value.get("status") if isinstance(value, dict) else value) == "unknown"]
        reasons = list(reasons or []) or [f"{name}: incomplete verification" for name in unknown]
        super().__init__(
            "STL readback needs review; delivery was withheld."
            if stage == "readback"
            else "Candidate needs review; delivery was withheld.",
            next_step="Inspect the review reasons, resolve unsupported or incomplete checks, and compare again. Keep delivery withheld until the candidate is ready.",
            details={
                "session_id": session_id,
                "current_version": version,
                "stage": stage,
                "review_reasons": reasons,
                "unknown_checks": unknown,
                "checks": deepcopy(checks),
            },
        )


def recovery_fields(error):
    """Serialize typed, code-based recovery fields without parsing messages."""
    result = {}
    code = getattr(error, "code", None)
    # Runtime errors from an older or nested worker may carry only their stable
    # category. Timeouts still require inspection before any repeated mutation.
    timeout_steps = {
        "timeout": "Reconnect to the same workspace and inspect session evidence and any output before deciding whether to retry. A timeout does not prove that no state was committed.",
        "live_timeout": "Query blender_live_result with request_id before attempting another live edit.",
    }
    for key in ("retryable", "next_step"):
        value = getattr(error, key, None)
        remote = getattr(error, "details", None)
        if value is None and isinstance(remote, dict) and remote.get("code") == code:
            value = remote.get(key)
        if value is None and code in timeout_steps:
            value = False if key == "retryable" else timeout_steps[code]
        if value is not None:
            result[key] = value
    if hasattr(error, "details"):
        result["details"] = error.details
    return result
