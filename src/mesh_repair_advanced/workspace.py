"""Persistent repair workspaces: immutable versions, branches and shared budgets."""

from __future__ import annotations
from contextlib import contextmanager
from copy import deepcopy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import time
import uuid

from .models import MeshData, RepairPolicy, ExecutionError
from .core import RepairSession
from .io import AssetIOError, ReadbackReviewError, load_mesh, staged_mesh
from .backends import get_backend
from .errors import DeliveryReviewError, RecoveryError, StaleVersionError, WorkspaceBusyError


def _json_write(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2)
    fd, name = tempfile.mkstemp(prefix=".state-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf8") as stream:
            stream.write(data)
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def _identifier(value):
    if (
        not isinstance(value, str)
        or len(value) != 32
        or any(c not in "0123456789abcdef" for c in value)
    ):
        raise ValueError(
            "session_id must be a workspace-issued 32-character identifier"
        )
    return value


class WorkspaceManager:
    def __init__(
        self,
        root,
        *,
        blender_executable=None,
        timeout=90,
        allow_code_execution=False,
        live_directory=None,
    ):
        self.root = Path(root).expanduser().resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.blender_executable = blender_executable
        self.timeout = timeout
        self.allow_code_execution = allow_code_execution
        self.live_directory = live_directory

    @contextmanager
    def _lock(self):
        # The OS releases this lock even after a native crash or SIGKILL.
        path = self.root / ".workspace.advisory-lock"
        deadline = time.monotonic() + 10
        with path.open("a+b") as stream:
            if os.name == "nt":
                import msvcrt

                if path.stat().st_size == 0:
                    stream.write(b"0")
                    stream.flush()

                def acquire():
                    stream.seek(0)
                    msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)

                def release():
                    stream.seek(0)
                    msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                def acquire():
                    fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)

                def release():
                    fcntl.flock(stream.fileno(), fcntl.LOCK_UN)

            while True:
                try:
                    acquire()
                    break
                except (BlockingIOError, OSError):
                    if time.monotonic() > deadline:
                        raise WorkspaceBusyError()
                    time.sleep(0.02)
            try:
                yield
            finally:
                release()

    def check_output_path(self, target):
        path = Path(target).expanduser().resolve()
        if path.is_relative_to(self.root) and not path.is_relative_to(
            self.root / "exports"
        ):
            raise ValueError(
                "output cannot overwrite workspace state; use its exports directory or an external path"
            )
        for manifest_path in (self.root / "sessions").glob("*.json"):
            manifest = json.loads(manifest_path.read_text())
            origin = manifest.get("origin", {})
            for key in ("input_path", "blend_path"):
                if origin.get(key) and path == Path(origin[key]).expanduser().resolve():
                    raise ValueError("output cannot overwrite a tracked original asset")
        return path

    def _path(self, session_id):
        return self.root / "sessions" / (_identifier(session_id) + ".json")

    def _read(self, session_id):
        path = self._path(session_id)
        if not path.is_file():
            raise RecoveryError(
                "unknown session_id in this workspace",
                code="unknown_session",
                next_step="Use a session ID returned by this server in the same workspace. Reopen the original input if that session is unavailable.",
                details={"session_id": session_id},
            )
        return json.loads(path.read_text())

    def _blob(self, mesh):
        extra = hashlib.sha256(
            json.dumps(mesh.metadata, sort_keys=True, allow_nan=False).encode()
        ).hexdigest()[:16]
        target = self.root / "blobs" / (mesh.fingerprint() + "-" + extra + ".npz")
        if not target.exists():
            import numpy as np

            target.parent.mkdir(parents=True, exist_ok=True)
            fd, name = tempfile.mkstemp(prefix=".blob-", dir=target.parent)
            try:
                with os.fdopen(fd, "wb") as stream:
                    np.savez_compressed(
                        stream,
                        vertices=mesh.vertices,
                        faces=mesh.faces,
                        metadata_json=json.dumps(mesh.metadata, allow_nan=False),
                    )
                os.replace(name, target)
            finally:
                if os.path.exists(name):
                    os.unlink(name)
        return str(target.relative_to(self.root))

    def _mesh(self, relative):
        path = (self.root / relative).resolve()
        if not path.is_relative_to(self.root / "blobs"):
            raise ValueError("checkpoint outside workspace blob directory")
        # Internal NPZ snapshots record provenance without exporting visual channels.
        import numpy as np

        with np.load(path, allow_pickle=False) as payload:
            metadata = json.loads(str(payload["metadata_json"].item()))
            return MeshData(payload["vertices"], payload["faces"], metadata)

    def _job(self, manifest):
        return self.root / "jobs" / (manifest["job_id"] + ".json")

    def _audit(self, manifest, kind, details):
        record = {
            "time_unix": time.time(),
            "session_id": manifest["id"],
            "kind": kind,
            **details,
        }
        target = self.root / "jobs" / (manifest["job_id"] + ".jsonl")
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("a", encoding="utf8") as stream:
            stream.write(json.dumps(record, allow_nan=False) + "\n")

    def _delegate(self, method, arguments, backend):
        if backend != "blender" or importlib.util.find_spec("bpy") is not None:
            return None
        from .runtime import BlenderRunner

        runner = BlenderRunner(
            self.blender_executable,
            timeout=self.timeout,
            allow_code_execution=self.allow_code_execution,
        )
        reply = runner.call(
            "workspace_call",
            {
                "workspace_root": str(self.root),
                "method": method,
                "arguments": arguments,
            },
        )
        if not reply.get("ok"):
            raise ExecutionError(reply.get("error", {}))
        return reply["result"]

    def _session(self, manifest, version=None):
        entry = manifest["versions"][
            manifest["current_version"] if version is None else version
        ]
        state = deepcopy(entry["state"])
        job = json.loads(self._job(manifest).read_text())
        state["steps"] = job["attempts"]
        return RepairSession.from_state(
            self._mesh(manifest["original"]), self._mesh(entry["mesh"]), state
        )

    def _version(self, manifest, session, kind, details):
        entry = {
            "mesh": self._blob(session.mesh),
            "state": session.state(),
            "kind": kind,
            "details": details,
            "time_unix": time.time(),
        }
        manifest["versions"].append(entry)
        manifest["current_version"] = len(manifest["versions"]) - 1
        _json_write(self._path(manifest["id"]), manifest)
        self._audit(manifest, kind, {"version": manifest["current_version"], **details})

    def open(
        self,
        input_path,
        *,
        backend="auto",
        profile="surface",
        policy=None,
        geometry_only=False,
        origin=None,
        label=None,
        task_description="",
        protected_regions=None,
        reference_images=None,
        acceptance=None,
    ):
        if not isinstance(geometry_only, bool):
            raise ValueError("geometry_only must be boolean")
        if not isinstance(task_description, str) or len(task_description) > 16384:
            raise ValueError("task_description must be a string up to 16384 characters")
        if protected_regions is not None and not isinstance(protected_regions, list):
            raise ValueError("protected_regions must be a list")
        if reference_images is not None and (
            not isinstance(reference_images, list)
            or len(reference_images) > 6
            or not all(isinstance(p, str) for p in reference_images)
        ):
            raise ValueError(
                "reference_images must contain at most 6 local image paths"
            )
        overrides = dict(policy or {})
        overrides.pop("profile", None)
        if geometry_only:
            overrides["geometry_only"] = True
        selected = RepairPolicy.for_profile(profile, **overrides)
        if acceptance is not None:
            from .acceptance import freeze_contract

            acceptance = freeze_contract(acceptance, selected)
        params = {
            "input_path": str(input_path),
            "acceptance": acceptance,
            "backend": backend,
            "profile": profile,
            "policy": overrides,
            "geometry_only": geometry_only,
            "origin": origin,
            "label": label,
            "task_description": task_description,
            "protected_regions": protected_regions,
            "reference_images": reference_images,
        }
        delegated = self._delegate("open", params, backend)
        if delegated is not None:
            return delegated
        mesh = load_mesh(input_path, geometry_only=selected.geometry_only)
        if protected_regions:
            from .localization import resolve_region
            from dataclasses import replace

            protected = set(selected.protected_vertices)
            for region in protected_regions:
                protected.update(resolve_region(mesh, region)["vertex_indices"])
            selected = replace(selected, protected_vertices=tuple(protected))
        session = RepairSession(mesh, backend=backend, policy=selected)
        with self._lock():
            sid = uuid.uuid4().hex
            references = []
            for source in reference_images or []:
                path = Path(source).expanduser().resolve()
                if path.stat().st_size > 4 * 1024 * 1024:
                    raise ValueError("reference image exceeds 4 MiB")
                raw = path.read_bytes()
                suffix = (
                    ".png"
                    if raw.startswith(b"\x89PNG\r\n\x1a\n")
                    else ".jpg"
                    if raw.startswith(b"\xff\xd8")
                    else None
                )
                if suffix is None:
                    raise ValueError("reference image must be PNG or JPEG")
                target = (
                    self.root
                    / "tasks"
                    / sid
                    / ("reference-" + hashlib.sha256(raw).hexdigest()[:16] + suffix)
                )
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(raw)
                references.append({"path": str(target), "role": "user_reference"})
            manifest = {
                "schema_version": "1.0",
                "id": sid,
                "job_id": sid,
                "label": label,
                "parent": None,
                "origin": deepcopy(
                    origin
                    or {"input_path": str(Path(input_path).expanduser().resolve())}
                ),
                "original": self._blob(mesh),
                "backend": session.backend.name,
                "versions": [],
                "current_version": 0,
                "task": {
                    "description": task_description,
                    "reference_images": references,
                },
                "acceptance": acceptance,
                "created_unix": time.time(),
                "semantic_review": None,
            }
            _json_write(self._job(manifest), {"attempts": 0, "observations": 0})
            self._version(manifest, session, "open", {})
        return {
            "session_id": sid,
            "version": 0,
            "result": session.result().to_dict(),
            "origin": manifest["origin"],
        }

    def get_result(self, session_id):
        m = self._read(session_id)
        delegated = self._delegate(
            "get_result", {"session_id": session_id}, m["backend"]
        )
        if delegated is not None:
            return delegated
        with self._lock():
            m = self._read(session_id)
            session = self._session(m)
            return {
                "session_id": session_id,
                "version": m["current_version"],
                "result": session.result().to_dict(),
                "origin": m["origin"],
                "semantic_review": m.get("semantic_review"),
            }

    def inspect(self, session_id, *, locate=True, limit=100, face_offset=0):
        if type(locate) is not bool:
            raise ValueError("locate must be boolean")
        m = self._read(session_id)
        delegated = self._delegate(
            "inspect",
            {"session_id": session_id, "locate": locate, "limit": limit, "face_offset": face_offset},
            m["backend"],
        )
        if delegated is not None:
            return delegated
        with self._lock():
            m = self._read(session_id)
            session = self._session(m)
            status, review_reasons = session.review_status()
            result = {
                "session_id": session_id,
                "version": m["current_version"],
                "diagnostics": session.inspect(),
                "face_changes": session.face_changes(offset=face_offset),
                "status": status,
                "review_reasons": review_reasons,
                "capabilities": session.capabilities(),
                "policy": session.policy.to_dict(),
                "fingerprint": session.mesh.fingerprint(),
                "steps_used": session._steps,
                "steps_remaining": max(0, session.policy.max_steps - session._steps),
                "last_events": deepcopy(session.events[-5:]),
                "semantic_review": m.get("semantic_review"),
            }
            result["task"] = deepcopy(m.get("task", {}))
            result["acceptance"] = deepcopy(m.get("acceptance"))
            result["images"] = deepcopy(m.get("task", {}).get("reference_images", []))
            source = session.mesh.metadata.get("blender_source", {})
            result["coordinate_context"] = {
                "space": source.get(
                    "coordinate_space",
                    session.mesh.metadata.get("coordinate_space", "input_space"),
                ),
                "scene_scale_length": source.get("scene_scale_length"),
                "matrix_world": source.get("matrix_world"),
                "units": session.mesh.metadata.get("units", "input_units"),
            }
            if locate:
                from .localization import locate_defects

                result["defects"] = locate_defects(
                    session.mesh, backend=session.backend.name, limit=limit
                )
            return result

    def operation_status(self, operation_id):
        from .operation_recovery import operation_status

        return operation_status(self, operation_id)

    def apply(
        self,
        session_id,
        operation,
        parameters=None,
        *,
        region=None,
        expected_version=None,
        operation_id=None,
    ):
        arguments = {
            "session_id": session_id,
            "operation": operation,
            "parameters": parameters,
            "region": region,
            "expected_version": expected_version,
        }
        return self._apply_edit("apply", arguments, operation_id)

    def apply_batch(
        self, session_id, operations, *, expected_version=None, operation_id=None
    ):
        if not isinstance(operations, list) or not 1 <= len(operations) <= 100:
            raise ValueError("batch requires 1..100 operations")
        arguments = {
            "session_id": session_id,
            "operations": operations,
            "expected_version": expected_version,
        }
        return self._apply_edit("apply_batch", arguments, operation_id)

    def _apply_edit(self, method, arguments, operation_id):
        from .operation_recovery import EditReceipt

        session_id = arguments["session_id"]
        receipt = None
        if operation_id is not None:
            receipt = EditReceipt(self, operation_id, method, arguments)
            replayed = receipt.replay()
            if replayed is not None:
                return replayed

        manifest = self._read(session_id)
        delegated = self._delegate(
            method, {**arguments, "operation_id": operation_id}, manifest["backend"]
        )
        if delegated is not None:
            return delegated
        with self._lock():
            # Two workers can arrive before the first one creates its receipt.
            if receipt:
                replayed = receipt.replay()
                if replayed is not None:
                    return replayed
            manifest = self._read(session_id)
            version = manifest["current_version"]
            expected = arguments["expected_version"]
            if expected is not None and expected != version:
                raise StaleVersionError(
                    expected, version, session_id,
                    "session version changed; inspect before applying an operation",
                )
            session = self._session(manifest)
            job_path = self._job(manifest)
            job = json.loads(job_path.read_text())
            if method == "apply_batch":
                attempts = len(arguments["operations"])
                if job["attempts"] + attempts > session.policy.max_steps:
                    raise ValueError("batch exceeds remaining shared action budget")
            else:
                params = dict(arguments["parameters"] or {})
                if arguments["region"] is not None:
                    if "region" in params:
                        raise ValueError("provide region once")
                    params["region"] = arguments["region"]
                attempts = int(job["attempts"] < session.policy.max_steps)

            if receipt:
                receipt.reserve(version)
            if attempts:
                job["attempts"] += attempts
                _json_write(job_path, job)
            if method == "apply_batch":
                event = session.apply_batch(deepcopy(arguments["operations"]))
                kind, details = "batch", {"event": event}
            else:
                operation = arguments["operation"]
                event = session.apply(operation, params)
                kind, details = "apply", {"event": event, "operation": operation}

            reply = {
                "session_id": session_id,
                "version": version + 1,
                "event": event,
                "result": session.result().to_dict(),
            }
            if receipt:
                reply["operation_id"] = operation_id
                details["operation_id"] = operation_id
                reply = receipt.stage(reply)
            manifest["semantic_review"] = None
            self._version(manifest, session, kind, details)
            return reply

    def elements(
        self,
        session_id,
        *,
        kind="edges",
        region=None,
        offset=0,
        limit=100,
        expected_version=None,
    ):
        from .elements import describe_elements

        with self._lock():
            m = self._read(session_id)
            if (
                expected_version is not None
                and expected_version != m["current_version"]
            ):
                raise StaleVersionError(expected_version, m["current_version"], session_id)
            mesh = self._mesh(m["versions"][m["current_version"]]["mesh"])
            result = describe_elements(
                mesh, kind, region=region, offset=offset, limit=limit
            )
            return {"session_id": session_id, "version": m["current_version"], **result}

    def verify(
        self, session_id, *, options=None, reference="initial", expected_version=None
    ):
        if reference not in ("initial", "none"):
            raise ValueError("reference must be initial or none")
        m = self._read(session_id)
        delegated = self._delegate(
            "verify",
            {
                "session_id": session_id,
                "options": options,
                "reference": reference,
                "expected_version": expected_version,
            },
            m["backend"],
        )
        if delegated is not None:
            return delegated
        from .verification import verify_mesh

        with self._lock():
            m = self._read(session_id)
            if (
                expected_version is not None
                and expected_version != m["current_version"]
            ):
                raise StaleVersionError(expected_version, m["current_version"], session_id)
            mesh = self._mesh(m["versions"][m["current_version"]]["mesh"])
            original = self._mesh(m["original"]) if reference == "initial" else None
            report = verify_mesh(mesh, reference=original, options=options)
            self._audit(
                m,
                "verify",
                {
                    "version": m["current_version"],
                    "verification_status": report["status"],
                },
            )
            return {
                "session_id": session_id,
                "version": m["current_version"],
                "verification": report,
                "geometry_status_overridden": False,
                "fingerprint": mesh.fingerprint(),
            }

    def _delivery_evidence(self, manifest, session):
        from .acceptance import evaluate, freeze_contract

        contract = manifest.get("acceptance")
        if contract is None:
            contract = freeze_contract({}, session.policy)
        evidence = evaluate(
            manifest["id"],
            manifest["current_version"],
            session,
            self._mesh(manifest["original"]),
            contract,
        )
        path = (
            self.root
            / "evidence"
            / manifest["id"]
            / (evidence["evidence_id"] + ".json")
        )
        if not path.exists():
            _json_write(path, evidence)
        return evidence

    def finalize(self, session_id, *, expected_version=None):
        manifest = self._read(session_id)
        args = {"session_id": session_id, "expected_version": expected_version}
        delegated = self._delegate("finalize", args, manifest["backend"])
        if delegated is not None:
            return delegated
        with self._lock():
            manifest = self._read(session_id)
            if (
                expected_version is not None
                and expected_version != manifest["current_version"]
            ):
                raise StaleVersionError(
                    expected_version, manifest["current_version"], session_id,
                    "session version changed before finalization",
                )
            evidence = self._delivery_evidence(manifest, self._session(manifest))
            self._audit(
                manifest,
                "finalize",
                {
                    "version": evidence["version"],
                    "evidence_id": evidence["evidence_id"],
                },
            )
            return evidence

    def fork(self, session_id, *, version=None, label=None):
        with self._lock():
            m = self._read(session_id)
            selected = m["current_version"] if version is None else version
            if type(selected) is not int or not 0 <= selected < len(m["versions"]):
                raise ValueError("unknown version")
            sid = uuid.uuid4().hex
            child = deepcopy(m)
            child.update(
                {
                    "id": sid,
                    "label": label,
                    "parent": {"session_id": session_id, "version": selected},
                    "versions": [deepcopy(m["versions"][selected])],
                    "backend": m["versions"][selected]["state"]["backend"],
                    "current_version": 0,
                    "semantic_review": None,
                }
            )
            _json_write(self._path(sid), child)
            self._audit(child, "fork", {"parent": child["parent"]})
            return {
                "session_id": sid,
                "version": 0,
                "parent": child["parent"],
                "shared_action_budget": True,
            }

    def set_backend(self, session_id, backend, *, expected_version=None):
        if backend not in ("auto", "numpy", "native", "blender"):
            raise ValueError("unsupported backend")
        delegated = self._delegate(
            "set_backend",
            {
                "session_id": session_id,
                "backend": backend,
                "expected_version": expected_version,
            },
            backend,
        )
        if delegated is not None:
            return delegated
        with self._lock():
            m = self._read(session_id)
            if (
                expected_version is not None
                and m["current_version"] != expected_version
            ):
                raise StaleVersionError(expected_version, m["current_version"], session_id)
            entry = m["versions"][m["current_version"]]
            state = deepcopy(entry["state"])
            chosen = get_backend(backend)
            state["backend"] = chosen.name
            state["steps"] = json.loads(self._job(m).read_text())["attempts"]
            session = RepairSession.from_state(
                self._mesh(m["original"]), self._mesh(entry["mesh"]), state
            )
            previous = m["backend"]
            m["backend"] = chosen.name
            m["semantic_review"] = None
            self._version(
                m,
                session,
                "set_backend",
                {"previous_backend": previous, "backend": chosen.name},
            )
            return {
                "session_id": session_id,
                "version": m["current_version"],
                "result": session.result().to_dict(),
                "action_budget_reset": False,
            }

    def restore(self, session_id, version, *, expected_version=None):
        with self._lock():
            m = self._read(session_id)
            if type(version) is not int or not 0 <= version < len(m["versions"]):
                raise ValueError("unknown version")
            if (
                expected_version is not None
                and m["current_version"] != expected_version
            ):
                raise StaleVersionError(expected_version, m["current_version"], session_id)
            restored = deepcopy(m["versions"][version])
            restored.update({"kind": "restore", "details": {"from_version": version}})
            m["versions"].append(restored)
            m["current_version"] = len(m["versions"]) - 1
            m["semantic_review"] = None
            m["backend"] = restored["state"]["backend"]
            _json_write(self._path(session_id), m)
            self._audit(
                m, "restore", {"from_version": version, "version": m["current_version"]}
            )
            return {
                "session_id": session_id,
                "version": m["current_version"],
                "restored_version": version,
                "budget_reset": False,
            }

    def compare(self, session_ids):
        if not isinstance(session_ids, list) or not 2 <= len(session_ids) <= 16:
            raise ValueError("compare needs 2..16 session IDs")
        manifests = [self._read(sid) for sid in session_ids]
        if len(set(session_ids)) != len(session_ids):
            raise ValueError("compare needs distinct session IDs for separate branches")
        if len({m["job_id"] for m in manifests}) != 1:
            raise ValueError(
                "compare branches of one task, with a common original reference"
            )
        from .agent import quality_key

        candidates = []
        for sid in session_ids:
            result = self.get_result(sid)
            report = result["result"]
            candidates.append(
                {
                    "session_id": sid,
                    "version": result["version"],
                    "status": report["status"],
                    "diagnostics": report["after"],
                    "quality_key": list(quality_key(report["after"], report["policy"])),
                    "review_reasons": report["review_reasons"],
                }
            )
        candidates.sort(key=lambda c: c["quality_key"])
        return {
            "candidates": candidates,
            "geometric_preference": candidates[0]["session_id"],
            "semantic_acceptance": False,
            "limitations": [
                "Ranking compares checked geometry, not design intent or visual quality."
            ],
        }

    def export(
        self,
        session_id,
        output_path,
        *,
        overwrite=False,
        accept_needs_review=False,
        expected_version=None,
    ):
        if type(accept_needs_review) is not bool or type(overwrite) is not bool:
            raise ValueError("export flags must be boolean")
        m = self._read(session_id)
        delegated = self._delegate(
            "export",
            {
                "session_id": session_id,
                "output_path": str(output_path),
                "overwrite": overwrite,
                "accept_needs_review": accept_needs_review,
                "expected_version": expected_version,
            },
            m["backend"],
        )
        if delegated is not None:
            return delegated
        with self._lock():
            m = self._read(session_id)
            if (
                expected_version is not None
                and expected_version != m["current_version"]
            ):
                raise StaleVersionError(expected_version, m["current_version"], session_id)
            session = self._session(m)
            result = session.result()
            evidence = (
                self._delivery_evidence(m, session)
                if m.get("acceptance") is not None
                else None
            )
            status = evidence["delivery"]["status"] if evidence else result.status
            if status == "failed":
                raise RecoveryError(
                    "Failed repair or delivery checks; restore or repair before export",
                    code="delivery_failed",
                    next_step="Inspect failed checks, repair or correct the CAD source, then compare again before delivery.",
                    details={"session_id": session_id, "current_version": m["current_version"],
                             "checks": evidence["verification"]["checks"] if evidence else {}},
                )
            if status == "needs_review" and not accept_needs_review:
                raise DeliveryReviewError(
                    session_id=session_id,
                    version=m["current_version"],
                    reasons=evidence["delivery"]["review_reasons"] if evidence else result.review_reasons,
                    checks=evidence["verification"]["checks"] if evidence else {},
                )
            target = self.check_output_path(output_path)
            original = Path(m["origin"].get("input_path", "")).expanduser().resolve()
            if target == original:
                raise ValueError("cannot overwrite original asset")
            delivery = {"version": m["current_version"]}
            with staged_mesh(result.mesh, target, overwrite=overwrite) as (
                path,
                decoded,
            ):
                if decoded is not None:
                    from .acceptance import verify_stl_readback

                    contract = m.get("acceptance")
                    readback = verify_stl_readback(
                        decoded,
                        status,
                        contract
                        if contract is not None
                        else {"require_closed": session.policy.require_closed},
                        self._mesh(m["original"]) if contract is not None else None,
                    )
                    status = readback["status"]
                    if status == "needs_review" and not accept_needs_review:
                        raise ReadbackReviewError(
                            session_id=session_id,
                            version=m["current_version"],
                            reasons=readback.get("review_reasons", []),
                            stage="readback",
                            checks=readback.get("checks", {}),
                        )
                    delivery["readback"] = readback
            delivery.update(status=status, candidate_only=status != "ready")
            if evidence:
                delivery.update(
                    evidence_id=evidence["evidence_id"], geometry_status=result.status
                )
            self._audit(m, "export", {"path": str(path), **delivery})
            return {"output_path": str(path), **delivery}

    def list_sessions(self):
        rows = []
        for path in sorted((self.root / "sessions").glob("*.json")):
            m = json.loads(path.read_text())
            rows.append(
                {
                    "session_id": m["id"],
                    "label": m["label"],
                    "backend": m["backend"],
                    "version": m["current_version"],
                    "versions": len(m["versions"]),
                    "parent": m["parent"],
                }
            )
        return {"sessions": rows}

    def record_review(
        self, session_id, *, accepted, note, reviewer="model", expected_version=None
    ):
        if (
            type(accepted) is not bool
            or not isinstance(note, str)
            or not note.strip()
            or len(note) > 10000
        ):
            raise ValueError(
                "review requires boolean accepted and a non-empty note up to 10000 characters"
            )
        if reviewer not in ("human", "model"):
            raise ValueError("reviewer must be human or model")
        with self._lock():
            m = self._read(session_id)
            if (
                expected_version is not None
                and expected_version != m["current_version"]
            ):
                raise StaleVersionError(expected_version, m["current_version"], session_id)
            m["semantic_review"] = {
                "accepted": accepted,
                "note": note,
                "reviewer": reviewer,
                "version": m["current_version"],
                "time_unix": time.time(),
            }
            _json_write(self._path(session_id), m)
            self._audit(m, "review", m["semantic_review"])
            return {
                "session_id": session_id,
                "review": m["semantic_review"],
                "geometry_status_overridden": False,
                "review_is_caller_assertion": True,
            }

    def capabilities(self, backend="auto"):
        delegated = self._delegate("capabilities", {"backend": backend}, backend)
        if delegated is not None:
            return delegated
        from .operations import operation_specs

        chosen = get_backend(backend)
        return {"backend": chosen.name, "operations": operation_specs(chosen)}

    def explore(
        self, session_id, *, max_iterations=8, planner=None, auto_observe=False
    ):
        self._read(session_id)
        # Planning runs in the caller; each Blender action is independently isolated.
        from .agent import explore

        return explore(
            self,
            session_id,
            planner=planner,
            max_iterations=max_iterations,
            auto_observe=auto_observe,
        )

    def observe(
        self,
        session_id,
        *,
        views=None,
        resolution=512,
        overlays=False,
        samples=8,
        reference_bounds=None,
        expected_version=None,
    ):
        m = self._read(session_id)
        output = self.root / "observations" / session_id
        with self._lock():
            m = self._read(session_id)
            if (
                expected_version is not None
                and expected_version != m["current_version"]
            ):
                raise StaleVersionError(expected_version, m["current_version"], session_id)
            entry = deepcopy(m["versions"][m["current_version"]])
            origin = deepcopy(m["origin"])
            job = json.loads(self._job(m).read_text())
            if job["observations"] >= 32:
                raise ValueError("shared observation budget exhausted")
            job["observations"] += 1
            _json_write(self._job(m), job)
            if reference_bounds is None:
                reference_bounds = job.get("reference_bounds")
        from .runtime import BlenderRunner

        live_directory = self.live_directory if origin.get("live") else None
        runner = BlenderRunner(
            self.blender_executable, timeout=self.timeout, live_directory=live_directory
        )
        options = {
            "output_dir": str(output),
            "views": views,
            "resolution": resolution,
            "overlays": overlays,
            "samples": samples,
        }
        if reference_bounds is not None:
            options["reference_bounds"] = reference_bounds
        candidate = str(self.root / entry["mesh"])
        if origin.get("blend_path") or origin.get("live"):
            options.update(
                {
                    "object_name": origin.get("object_name"),
                    "candidate_path": candidate,
                    "geometry_only": entry["state"]["policy"]["geometry_only"],
                }
            )
            if origin.get("blend_path") and not origin.get("live"):
                options["blend_path"] = origin["blend_path"]
            reply = runner.call("observe", options)
        else:
            options["mesh_path"] = candidate
            reply = runner.call("observe_mesh", options)
        if not reply.get("ok"):
            raise ExecutionError(reply.get("error", {}))
        result = reply["result"]
        result.update({"session_id": session_id, "version": m["current_version"]})
        if result.get("world_bounds") and reference_bounds is None:
            with self._lock():
                job = json.loads(self._job(m).read_text())
                job.setdefault("reference_bounds", result["world_bounds"])
                _json_write(self._job(m), job)
        self._audit(
            m,
            "observe",
            {
                "version": m["current_version"],
                "images": [v.get("path") for v in result.get("images", [])],
            },
        )
        return result

    def apply_to_blender(
        self,
        session_id,
        output_blend,
        *,
        accept_needs_review=False,
        hide_original=False,
        name=None,
        expected_version=None,
    ):
        state = self.get_result(session_id)
        with self._lock():
            m = self._read(session_id)
            if (
                state["version"] != m["current_version"]
                or expected_version is not None
                and expected_version != m["current_version"]
            ):
                raise ValueError(
                    "session version changed before writeback; inspect and retry"
                )
            origin = deepcopy(m["origin"])
            entry = deepcopy(m["versions"][m["current_version"]])
            target = self.check_output_path(output_blend)
        if type(accept_needs_review) is not bool or type(hide_original) is not bool:
            raise ValueError("Blender apply flags must be boolean")
        evidence = (
            self.finalize(session_id, expected_version=state["version"])
            if m.get("acceptance") is not None
            else None
        )
        status = (
            evidence["delivery"]["status"] if evidence else state["result"]["status"]
        )
        if status == "failed":
            raise ValueError(
                "Failed repair or delivery checks; restore or repair before Blender writeback"
            )
        if status == "needs_review" and not accept_needs_review:
            raise ValueError(
                "candidate needs review; explicit accept_needs_review=True is required"
            )
        if not origin.get("blend_path") and not origin.get("live"):
            raise ValueError(
                "open a Blender object or import the asset first to preserve scene provenance"
            )
        from .runtime import BlenderRunner

        runner = BlenderRunner(
            self.blender_executable,
            timeout=self.timeout,
            live_directory=self.live_directory if origin.get("live") else None,
        )
        args = {
            "object_name": origin.get("object_name"),
            "candidate_path": str(self.root / entry["mesh"]),
            "output_blend": str(target),
            "geometry_only": entry["state"]["policy"]["geometry_only"],
            "hide_original": hide_original,
        }
        if name is not None:
            args["name"] = name
        if origin.get("blend_path") and not origin.get("live"):
            args["blend_path"] = origin["blend_path"]
        reply = runner.call("apply_candidate", args)
        if not reply.get("ok"):
            raise ExecutionError(reply.get("error", {}))
        result = reply["result"]
        result["geometry_status"] = state["result"]["status"]
        result["semantic_acceptance"] = False
        result["version"] = m["current_version"]
        if evidence:
            result.update(
                evidence_id=evidence["evidence_id"],
                delivery_status=status,
                candidate_only=status != "ready",
            )
        self._audit(m, "apply_to_blender", {"version": m["current_version"], **result})
        return result

    def benchmark(self, backend="numpy", output_dir=None, case_ids=None):
        """Write an exclusive run; existing output_dir is only its parent.

        Callers must use the returned output_directory/report_path. The shared
        benchmark writer also protects direct worker/result configuration paths.
        """
        if output_dir is None:
            output_dir = str(self.root / "benchmarks" / uuid.uuid4().hex)
        target = Path(output_dir).expanduser().resolve()
        if any(
            target.is_relative_to(self.root / name)
            for name in ("blobs", "sessions", "jobs", "builds")
        ):
            raise ValueError("benchmark output cannot overwrite workspace state")
        delegated = self._delegate(
            "benchmark",
            {"backend": backend, "output_dir": str(target), "case_ids": case_ids},
            backend,
        )
        if delegated is not None:
            return delegated
        from .benchmark import run_benchmark

        return run_benchmark(backend=backend, output_dir=str(target), case_ids=case_ids)

    def export_trajectory(
        self, session_id, output_path, *, include_branches=True, overwrite=False
    ):
        """Export geometry replay data, not fabricated RL rewards or semantic truth."""
        if type(include_branches) is not bool or type(overwrite) is not bool:
            raise ValueError("trajectory flags must be boolean")
        import zipfile

        with self._lock():
            selected = self._read(session_id)
            target = self.check_output_path(output_path)
            if target.suffix.lower() not in (".json", ".zip"):
                raise ValueError("trajectory output must be .json or .zip")
            if target.exists() and not overwrite:
                raise ValueError("trajectory output already exists")
            manifests = [selected]
            if include_branches:
                manifests = []
                for path in (self.root / "sessions").glob("*.json"):
                    item = json.loads(path.read_text())
                    if item["job_id"] == selected["job_id"]:
                        manifests.append(item)
            blobs = {m["original"] for m in manifests}
            sessions = []
            for item in manifests:
                versions = []
                for index, entry in enumerate(item["versions"]):
                    blobs.add(entry["mesh"])
                    versions.append(
                        {
                            "version": index,
                            "geometry_path": entry["mesh"],
                            "kind": entry["kind"],
                            "fingerprint": entry["state"]["current_fingerprint"],
                            "details": entry["details"],
                        }
                    )
                sessions.append(
                    {
                        "session_id": item["id"],
                        "parent": item["parent"],
                        "original_geometry_path": item["original"],
                        "current_version": item["current_version"],
                        "policy": item["versions"][0]["state"]["policy"],
                        "task": item.get("task", {}),
                        "review": item.get("semantic_review"),
                        "versions": versions,
                    }
                )
            audit_path = self.root / "jobs" / (selected["job_id"] + ".jsonl")
            events = (
                [json.loads(line) for line in audit_path.read_text().splitlines()]
                if audit_path.exists()
                else []
            )
            document = {
                "schema_version": "1.0",
                "job_id": selected["job_id"],
                "sessions": sessions,
                "events": events,
                "reward_labels_provided": False,
                "limitations": [
                    "Caller reviews are assertions, not authenticated human labels.",
                    "Geometry snapshots enable replay; original Blender scenes/textures are not bundled.",
                    "No model training or representative DiT success rate is inferred.",
                ],
            }
            media = set()
            for item in sessions:
                for ref in item.get("task", {}).get("reference_images", []):
                    if isinstance(ref, dict) and isinstance(ref.get("path"), str):
                        media.add(ref["path"])
            for event in events:
                if event.get("kind") == "observe":
                    media.update(
                        p for p in event.get("images", []) if isinstance(p, str)
                    )
            media_paths = {}
            for value in media:
                path = Path(value).resolve()
                if (
                    path.is_relative_to(self.root)
                    and path.is_file()
                    and path.suffix.lower() in (".png", ".jpg", ".jpeg")
                ):
                    media_paths[value] = str(path.relative_to(self.root))
            if target.suffix.lower() == ".zip":

                def relative_media(value):
                    if isinstance(value, str):
                        return media_paths.get(value, value)
                    if isinstance(value, list):
                        return [relative_media(v) for v in value]
                    if isinstance(value, dict):
                        return {k: relative_media(v) for k, v in value.items()}
                    return value

                document = relative_media(document)
            target.parent.mkdir(parents=True, exist_ok=True)
            fd, name = tempfile.mkstemp(
                prefix=".trajectory-", suffix=target.suffix, dir=target.parent
            )
            os.close(fd)
            temporary = Path(name)
            try:
                if target.suffix.lower() == ".zip":
                    with zipfile.ZipFile(
                        temporary, "w", zipfile.ZIP_DEFLATED
                    ) as archive:
                        archive.writestr(
                            "trajectory.json",
                            json.dumps(
                                document, ensure_ascii=False, allow_nan=False, indent=2
                            ),
                        )
                        for relative in sorted(blobs):
                            path = (self.root / relative).resolve()
                            if not path.is_relative_to(self.root / "blobs"):
                                raise ValueError("invalid geometry replay path")
                            archive.write(path, relative)
                        for relative in sorted(set(media_paths.values())):
                            archive.write(self.root / relative, relative)
                else:
                    temporary.write_text(
                        json.dumps(
                            document, ensure_ascii=False, allow_nan=False, indent=2
                        ),
                        encoding="utf8",
                    )
                if overwrite:
                    os.replace(temporary, target)
                else:
                    os.link(temporary, target)
            finally:
                temporary.unlink(missing_ok=True)
            return {
                "output_path": str(target),
                "sessions": len(sessions),
                "events": len(events),
                "geometry_snapshots": len(blobs),
                "geometry_bundled": target.suffix.lower() == ".zip",
                "reward_labels_provided": False,
            }
