"""Versioned review of proposed edits on local triangle surfaces.

The current revision is a pointer to an immutable node. Undo follows its
parent, and increments the session version even when returning to a previously
seen digest. A proposal can therefore never be accepted against a later edit.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
import json
from pathlib import Path
import sqlite3
from uuid import uuid4

from .geometry import (
    Surface,
    apply as edit_surface,
    inspect as diagnose,
    winding_after_deduplication,
)


class WorkspaceError(ValueError):
    """A refusal with a stable code suitable for a CLI or tool client."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


_SCHEMA = """
CREATE TABLE IF NOT EXISTS surfaces (
    digest TEXT PRIMARY KEY,
    payload TEXT NOT NULL,
    diagnostics TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY,
    version INTEGER NOT NULL,
    head INTEGER NOT NULL,
    original TEXT NOT NULL REFERENCES surfaces(digest)
);
CREATE TABLE IF NOT EXISTS nodes (
    session_id TEXT NOT NULL REFERENCES sessions(id),
    number INTEGER NOT NULL,
    parent INTEGER,
    digest TEXT NOT NULL REFERENCES surfaces(digest),
    PRIMARY KEY(session_id, number),
    FOREIGN KEY(session_id, parent) REFERENCES nodes(session_id, number)
);
CREATE TABLE IF NOT EXISTS proposals (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions(id),
    base_version INTEGER NOT NULL,
    action TEXT NOT NULL,
    digest TEXT NOT NULL REFERENCES surfaces(digest),
    disposition TEXT NOT NULL CHECK(disposition IN ('pending', 'accepted', 'rejected'))
);
CREATE TABLE IF NOT EXISTS events (
    sequence INTEGER PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions(id),
    occurred TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    detail TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS session_history ON events(session_id, sequence);
"""


def _json(value) -> str:
    return json.dumps(value, allow_nan=False, separators=(",", ":"))


def _review(metrics: dict) -> tuple[str, list[str]]:
    reasons = [
        f"{key}: {metrics[key]}"
        for key in (
            "unused_vertices",
            "degenerate_faces",
            "duplicate_faces",
            "nonmanifold_edges",
            "nonmanifold_vertices",
            "winding_conflicts",
            "inward_shells",
        )
        if metrics[key]
    ]
    if metrics["orientation_ambiguous"]:
        reasons.append("Orientation could not be determined for every shell.")
    if metrics["self_intersection"] is None:
        reasons.append("Self-intersection has not been verified.")
    elif metrics["self_intersection"]:
        reasons.append("Self-intersection detected.")
    return ("needs_review" if reasons else "ready"), reasons


def _regressions(
    before: dict, after: dict, action: str, load_source: Callable[[], Surface]
) -> list[str]:
    """Guard topology for the default surface profile (open boundaries allowed)."""
    checks = [
        "degenerate_faces",
        "duplicate_faces",
        "unused_vertices",
        "nonmanifold_edges",
        "nonmanifold_vertices",
        "winding_conflicts",
    ]
    # A third incident triangle masks winding on an otherwise two-sided edge.
    # Compare the surviving input faces only when cleanup reveals a conflict.
    if (
        action == "clean"
        and before["duplicate_faces"] > after["duplicate_faces"]
        and after["winding_conflicts"] > before["winding_conflicts"]
    ):
        before = {
            **before,
            "winding_conflicts": winding_after_deduplication(load_source()),
        }
    # Removing duplicate triangles may expose a legitimate open boundary.
    # Compare boundaries only when the original face incidence was reliable.
    if not before["duplicate_faces"] and not before["degenerate_faces"]:
        checks.append("boundary_edges")
    # A newly consistent, closed shell can now be diagnosed as inward. Compare
    # signs only if both inspections already describe the same number of shells.
    if (
        before["closed_shells"] == after["closed_shells"]
        and not before["winding_conflicts"]
        and not before["orientation_ambiguous"]
    ):
        checks.append("inward_shells")
    reasons = [
        f"{key} increased from {before[key]} to {after[key]}"
        for key in checks
        if after[key] > before[key]
    ]
    if after["self_intersection"] is True and before["self_intersection"] is not True:
        reasons.append("Candidate introduced a detected self-intersection.")
    return reasons


def _check_version(actual: int, expected: int | None) -> None:
    if expected is None:
        return
    if type(expected) is not int or expected < 0:
        raise WorkspaceError(
            "invalid_version", "expected_version must be a nonnegative integer"
        )
    if actual != expected:
        raise WorkspaceError(
            "stale_version", f"Expected version {expected}, found {actual}."
        )


class Workspace:
    """A directory of durable sessions, each with proposals and a decision history."""

    def __init__(self, path: str | Path):
        self.root = Path(path).expanduser().resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self._file = self.root / "workspace.sqlite3"
        with self._transaction() as connection:
            connection.executescript(_SCHEMA)

    @contextmanager
    def _transaction(self, *, write: bool = False) -> Iterator[sqlite3.Connection]:
        database = sqlite3.connect(self._file, isolation_level=None, timeout=15)
        database.row_factory = sqlite3.Row
        try:
            database.execute("PRAGMA foreign_keys = ON")
            database.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield database
            database.commit()
        except BaseException:
            database.rollback()
            raise
        finally:
            database.close()

    @staticmethod
    def _record(db, session: str, **detail) -> None:
        db.execute(
            "INSERT INTO events(session_id, detail) VALUES (?, ?)",
            (session, _json(detail)),
        )

    @staticmethod
    def _state(db, session: str) -> sqlite3.Row:
        row = db.execute(
            """SELECT s.version, s.head, n.parent, n.digest, o.diagnostics AS baseline,
                      c.diagnostics AS current
               FROM sessions s
               JOIN nodes n ON n.session_id=s.id AND n.number=s.head
               JOIN surfaces o ON s.original=o.digest
               JOIN surfaces c ON n.digest=c.digest
               WHERE s.id=?""",
            (session,),
        ).fetchone()
        if row is None:
            raise WorkspaceError(
                "unknown_session", "No such session in this workspace."
            )
        return row

    @staticmethod
    def _load(db, digest: str) -> Surface:
        row = db.execute(
            "SELECT payload FROM surfaces WHERE digest=?", (digest,)
        ).fetchone()
        if row is None:
            raise WorkspaceError("corrupt_snapshot", "The saved geometry is missing.")
        points, triangles = json.loads(row[0])
        result = Surface(points, triangles)
        if result.digest != digest:
            raise WorkspaceError(
                "corrupt_snapshot", "The stored surface fingerprint has changed."
            )
        return result

    @staticmethod
    def _store(db, digest, payload, diagnostics) -> None:
        db.execute(
            """INSERT INTO surfaces(digest, payload, diagnostics) VALUES (?, ?, ?)
               ON CONFLICT(digest) DO NOTHING""",
            (digest, payload, _json(diagnostics)),
        )

    @staticmethod
    def _report(session, state) -> dict:
        current = json.loads(state["current"])
        status, reasons = _review(current)
        return {
            "session_id": session,
            "version": state["version"],
            "digest": state["digest"],
            "before": json.loads(state["baseline"]),
            "current": current,
            "status": status,
            "review_reasons": reasons,
        }

    def open(self, surface: Surface) -> str:
        """Copy an immutable original into a new session at version zero."""
        if not isinstance(surface, Surface):
            raise TypeError("open expects an agentic_mesh.geometry.Surface")
        session = uuid4().hex
        digest = surface.digest
        payload = _json([surface.points, surface.triangles])
        diagnostics = diagnose(surface)
        with self._transaction(write=True) as db:
            self._store(db, digest, payload, diagnostics)
            db.execute("INSERT INTO sessions VALUES (?, 0, 0, ?)", (session, digest))
            db.execute("INSERT INTO nodes VALUES (?, 0, NULL, ?)", (session, digest))
            self._record(db, session, kind="open", version=0, digest=digest)
        return session

    def inspect(self, session: str) -> dict:
        """Read current diagnostics, original diagnostics and the delivery decision."""
        with self._transaction() as db:
            return self._report(session, self._state(db, session))

    def snapshot(
        self, session: str, *, expected_version: int | None = None
    ) -> tuple[Surface, dict]:
        """Read geometry and diagnostics from the same database snapshot."""
        with self._transaction() as db:
            state = self._state(db, session)
            _check_version(state["version"], expected_version)
            return self._load(db, state["digest"]), self._report(session, state)

    def surface(self, session: str) -> Surface:
        return self.snapshot(session)[0]

    def propose(
        self, session: str, action: str, *, expected_version: int | None = None
    ) -> dict:
        """Compute a candidate off-lock and save it only if the source is still current."""
        source, report = self.snapshot(session)
        _check_version(report["version"], expected_version)
        candidate = edit_surface(source, action)
        preview = diagnose(candidate)
        reasons = _regressions(report["current"], preview, action, lambda: source)
        digest = candidate.digest
        candidate_id = uuid4().hex
        payload = _json([candidate.points, candidate.triangles])
        with self._transaction(write=True) as db:
            _check_version(self._state(db, session)["version"], report["version"])
            self._store(db, digest, payload, preview)
            db.execute(
                "INSERT INTO proposals VALUES (?, ?, ?, ?, ?, 'pending')",
                (candidate_id, session, report["version"], action, digest),
            )
            self._record(
                db,
                session,
                kind="propose",
                version=report["version"],
                digest=report["digest"],
                candidate_id=candidate_id,
                candidate_digest=digest,
                action=action,
                reasons=reasons,
            )
        return dict(
            report,
            candidate_id=candidate_id,
            base_version=report["version"],
            candidate_digest=digest,
            preview=preview,
            action=action,
            admissible=not reasons,
            reasons=reasons,
        )

    def _decide(self, session, candidate, *, accepting, expected_version) -> dict:
        with self._transaction(write=True) as db:
            state = self._state(db, session)
            _check_version(state["version"], expected_version)
            proposal = db.execute(
                """SELECT p.*, s.diagnostics FROM proposals p
                   JOIN surfaces s ON s.digest=p.digest WHERE p.id=? AND p.session_id=?""",
                (candidate, session),
            ).fetchone()
            if proposal is None:
                raise WorkspaceError(
                    "unknown_candidate", "No such candidate in this session."
                )
            if proposal["disposition"] != "pending":
                raise WorkspaceError(
                    "candidate_decided", f"Candidate already {proposal['disposition']}."
                )
            if proposal["base_version"] != state["version"]:
                raise WorkspaceError(
                    "stale_candidate",
                    "Session advanced; propose again from its current geometry.",
                )
            version, digest = state["version"], state["digest"]
            if accepting:
                reasons = _regressions(
                    json.loads(state["current"]),
                    json.loads(proposal["diagnostics"]),
                    proposal["action"],
                    lambda: self._load(db, state["digest"]),
                )
                if reasons:
                    raise WorkspaceError("policy_refused", "; ".join(reasons))
                version += 1
                digest = proposal["digest"]
                db.execute(
                    "INSERT INTO nodes VALUES (?, ?, ?, ?)",
                    (session, version, state["head"], digest),
                )
                db.execute(
                    "UPDATE sessions SET head=?, version=? WHERE id=?",
                    (version, version, session),
                )
            db.execute(
                "UPDATE proposals SET disposition=? WHERE id=?",
                ("accepted" if accepting else "rejected", candidate),
            )
            self._record(
                db,
                session,
                kind="accept" if accepting else "reject",
                candidate_id=candidate,
                action=proposal["action"],
                version=version,
                digest=digest,
                previous_digest=state["digest"],
            )
            return self._report(session, self._state(db, session))

    def accept(
        self, session: str, candidate: str, *, expected_version: int | None = None
    ) -> dict:
        return self._decide(
            session, candidate, accepting=True, expected_version=expected_version
        )

    def reject(
        self, session: str, candidate: str, *, expected_version: int | None = None
    ) -> dict:
        return self._decide(
            session, candidate, accepting=False, expected_version=expected_version
        )

    def undo(self, session: str, *, expected_version: int | None = None) -> dict:
        """Return to the parent of the selected node, invalidating pending proposals."""
        with self._transaction(write=True) as db:
            state = self._state(db, session)
            _check_version(state["version"], expected_version)
            if state["parent"] is None:
                raise WorkspaceError(
                    "no_parent", "The session is already at its original geometry."
                )
            db.execute(
                "UPDATE sessions SET head=?, version=version+1 WHERE id=?",
                (state["parent"], session),
            )
            report = self._report(session, self._state(db, session))
            self._record(
                db,
                session,
                kind="undo",
                version=report["version"],
                digest=report["digest"],
                previous_digest=state["digest"],
            )
            return report

    def trace(self, session: str) -> list[dict]:
        """Return committed operations in event order, including proposal and decision IDs."""
        with self._transaction() as db:
            self._state(db, session)
            rows = db.execute(
                "SELECT occurred, detail FROM events WHERE session_id=? ORDER BY sequence",
                (session,),
            )
            return [
                dict(json.loads(row["detail"]), occurred=row["occurred"])
                for row in rows
            ]
