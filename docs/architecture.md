# Anatomy of a reviewable edit

A Surface is immutable. Its digest identifies its ordered vertices and triangles. The geometry kernel returns diagnostics or a new Surface. Inspection includes index defects, winding and a self-intersection field that stays unknown unless a check can establish it.

Workspace persists geometry, session revisions, proposals and decisions in SQLite. A proposal binds to a specific base revision. Acceptance is a distinct operation. Stale proposals cannot replace a newer decision. Undo advances the revision and restores earlier geometry, leaving an audit trail for another client.

The file workflow runs a small deterministic planner. It inspects before choosing cleanup or orientation and records its decisions. The JSON report and MCP inspection read the same session. The file adapter reopens each export and compares its digest before publishing a new file.

The Blender adapter snapshots one named base mesh in object-local coordinates in a background process. A source-file hash pins the scene. On export, it writes a new scene containing the original object and a separate candidate. Winding-only edits require verifiable polygon, UV and material correspondence. A topology change requires a deliberate geometry-only copy. The public interface never accepts Python source code as a tool argument.

Read geometry.py for the algorithms, workspace.py for persistence, workflow.py for the planner, blender.py and _blender_job.py for scene exchange, and interfaces.py for the CLI and tool catalog.
