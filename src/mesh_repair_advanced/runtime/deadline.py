"""Per-request process context inherited by isolated repair and Blender workers."""

import os
from pathlib import Path
import re
import time


DEADLINE_ENV = "_MESH_REPAIR_DEADLINE_MONOTONIC"
GROUP_ENV = "_MESH_REPAIR_WORKER_GROUP"
LIVE_HINT_ENV = "_MESH_REPAIR_LIVE_HINT"


def deadline_after(timeout):
    limit = time.monotonic() + timeout
    inherited = os.environ.get(DEADLINE_ENV)
    if inherited is not None:
        limit = min(limit, float(inherited))
    return limit


def remaining(deadline):
    return max(0.0, deadline - time.monotonic())


def shared_worker_group():
    return os.name == "posix" and os.environ.get(GROUP_ENV) == str(os.getpgrp())


def record_live_request(request_id):
    """Publish the ID before queueing, even if the worker later loses its reply."""
    name = os.environ.get(LIVE_HINT_ENV)
    if name:
        path = Path(name)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(request_id, encoding="ascii")
        os.replace(temporary, path)


def outstanding_live_request(path):
    try:
        identifier = path.read_text(encoding="ascii")
    except (OSError, UnicodeError):
        return None
    return identifier if re.fullmatch(r"[0-9a-f]{32}", identifier) else None


def forget_live_request():
    name = os.environ.get(LIVE_HINT_ENV)
    if name:
        Path(name).unlink(missing_ok=True)
