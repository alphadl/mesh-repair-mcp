"""Illustrate the worked examples in the README. No renderer or package required.

Run this file to regenerate the SVGs, or add --check to detect drift. These
are explanatory diagrams, not screenshots or a second source of tool output.
Geometry renders and their measurements live beside the runnable cases.
"""

import argparse
from html import escape
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "docs/images/tool-examples"
INK, MUTED, EDGE = "#172f38", "#526b73", "#c8d7d9"
ORANGE, TEAL, PALE = "#cb531c", "#087c70", "#e5eeef"
ACCENT = "currentColor"


def text(x, y, value, size=19, fill=INK, weight=600, anchor="middle"):
    return (
        f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" '
        f'fill="{fill}" text-anchor="{anchor}">{escape(str(value))}</text>'
    )


def path(d, fill="none", stroke=INK, width=2):
    return f'<path d="{d}" fill="{fill}" stroke="{stroke}" stroke-width="{width}"/>'


def dot(x, y, r=4, fill=ACCENT, stroke="none", width=2):
    return f'<circle cx="{x}" cy="{y}" r="{r}" fill="{fill}" stroke="{stroke}" stroke-width="{width}"/>'


def box(x, y, w, h, fill="white", stroke=EDGE, radius=6):
    return (
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{radius}" '
        f'fill="{fill}" stroke="{stroke}" stroke-width="1.8"/>'
    )


def place(svg, x=0, y=0, scale=1):
    return f'<g transform="translate({x} {y}) scale({scale})">{svg}</g>'


def tick(x, y):
    return place(path("M-9 0l6 6L9 -7", stroke=ACCENT, width=4), x, y)


def side(heading, diagram, caption):
    # In local coordinates each illustration has x ±204 and y ±61 to work in.
    return (
        text(0, -78, heading.upper(), 16, ACCENT, 700)
        + diagram
        + text(0, 95, caption, 20, INK, 600)
    )


def card(name, group, left, right):
    labels = [re.sub("<[^>]+>", " ", panel).split() for panel in (left, right)]
    description = " → ".join(" ".join(parts) for parts in labels)
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="940" height="280" viewBox="0 0 940 280" role="img" aria-labelledby="title desc">
<title id="title">{name} · illustrated example</title>
<desc id="desc">{description}</desc>
<defs>
<pattern id="hatch" width="9" height="9" patternUnits="userSpaceOnUse">
<rect width="9" height="9" fill="#fff1e5"/>
<path d="M-1 1L1 -1M0 9L9 0M8 10L10 8" stroke="{ORANGE}" stroke-width="2"/>
</pattern>
</defs>
<rect width="940" height="280" rx="16" fill="#f6f8f7"/>
<g font-family="Arial, Helvetica, sans-serif" stroke-linecap="round" stroke-linejoin="round">
{text(24, 34, name, 23, INK, 700, "start")}
{text(916, 32, group.upper(), 16, MUTED, 600, "end")}
{box(12, 49, 916, 219, "white", "#e0e9e7", 12)}
{path("M470 66V251", stroke="#e1e9e8")}
{dot(470, 158, 20, "#f6f8f7", EDGE)}
{path("M461 158H478M471 151L478 158L471 165", stroke=MUTED, width=2.5)}
<g transform="translate(239 162)" color="{ORANGE}">{left}</g>
<g transform="translate(701 162)" color="{TEAL}">{right}</g>
</g>
</svg>
'''


def note(label, detail, x=36):
    return text(x, -6, label, 22, INK, 700, "start") + text(
        x, 22, detail, 17, MUTED, 500, "start"
    )


def annotated(icon, label, detail):
    return place(icon, -109, 0, 0.88) + note(label, detail, -16)


def file_icon(ext):
    return (
        path("M-43-54H17L43-28V54H-43Z", "white", MUTED)
        + path("M17-54V-28H43", PALE, MUTED)
        + path("M-27-29H2M-27-17H8", stroke=EDGE, width=4)
        + box(-53, -3, 94, 37, "white", ACCENT)
        + text(-6, 23, ext, 21, ACCENT, 700)
    )


def list_icon(labels):
    return "".join(
        dot(-128, y - 6, 5) + text(-110, y, label, 19, INK, 600, "start")
        for label, y in zip(labels, (-32, 6, 44))
    )


def chain(*labels):
    """One ordered action per node."""
    n = len(labels)
    step = 262 / (n - 1)
    svg = path("M-131-13H131", stroke=EDGE, width=4)
    for i, label in enumerate(labels):
        x = round(-131 + i * step, 1)
        svg += dot(x, -13, 21, "white", ACCENT, 2.5) + text(
            x, -6, i + 1, 20, ACCENT, 700
        )
        svg += text(x, 34, label, 17)
    return svg


def revision(version, label, detail):
    icon = dot(0, 0, 46, "white", ACCENT, 3) + text(
        0, 10, f"r{version}", 31, ACCENT, 700
    )
    return annotated(icon, label, detail)


def history():
    svg = path("M-122 -45H121Q164 -45 164 -4T121 31H-122", stroke=EDGE, width=3)
    for i, label in enumerate(
        ("Open", "Propose", "Reject", "Propose", "Accept", "Undo")
    ):
        x, y = ((-122, 0, 122, 122, 0, -122)[i], -45 if i < 3 else 31)
        svg += dot(x, y, 14, "white", ACCENT) + text(x, y + 6, i + 1, 16, ACCENT)
        svg += text(x, y + 32, label, 16)
    return svg


def fork(parent="Parent", child="Branch"):
    return (
        path(
            "M-136 0H-74Q-57 0-57-16T-40-32H0M-74 0Q-57 0-57 16T-40 32H0",
            stroke=MUTED,
            width=3,
        )
        + dot(-136, 0, 14, "white", MUTED, 3)
        + dot(0, -32, 9, "white", MUTED, 3)
        + dot(0, 32, 9, ACCENT, ACCENT)
        + text(24, -25, parent, 19, INK, 600, "start")
        + text(24, 39, child, 19, ACCENT, 700, "start")
    )


def plate(measured):
    # 3.2 pixels per mm. The spacing difference remains true to the drawing.
    right = 65.6 if measured else 64
    c = ORANGE if measured else MUTED
    svg = box(-96, -56, 192, 128, PALE, MUTED, 1) + path(
        f"M-64 8V-50M{right} 8V-50M-64-42H{right}", stroke=c, width=1.7
    )
    for x, dx in ((-64, 8), (right, -8)):
        svg += dot(x, 8, 8, "white", c)
        svg += path(f"M{x - 13} 8h26 M{x}-5v26", stroke=c, width=1.4)
        svg += path(f"M{x}-42l{dx} -3v6z", c, c, 1)
    svg += text(0, -16, "40.50 mm" if measured else "40.00 mm", 19, c, 700)
    return place(svg, 0, -5, 0.94)


def shell(style="solid"):
    """Front triangle, rear apex and base rim in a fixed projection."""
    front = "M-76 46L-12-53L57 46Z"
    fills = (
        ("#ffe4cc", "#e5a27d", "#f4b98e")
        if style == "observed"
        else ("#dde8ea", "#aec2c8", "#adc4ca")
    )
    svg = (
        path("M-76 46L-12-53L79 3Z", fills[0], MUTED)
        + path("M-76 46L79 3L57 46Z", fills[1], MUTED)
        + path("M-12-53L79 3L57 46Z", fills[2], MUTED)
    )
    if style in ("open", "loop", "observed"):
        svg += path(front, stroke=ACCENT, width=4)
    elif style == "marked":
        svg += path(front, "url(#hatch)", ACCENT, 3)
    else:
        svg += path(
            front,
            "#d9efea" if style == "patch" else PALE,
            ACCENT if style == "patch" else MUTED,
            3,
        )
    if style == "loop":
        for x, y, k in ((-76, 46, 0), (57, 46, 2), (-12, -53, 3)):
            svg += dot(x, y, 14, ACCENT) + text(x, y + 6, k, 17, "white", 700)
    elif style in ("inward", "outward"):
        for x, d in ((-47, -1), (27, 1)):
            step = 32 * d
            start = x if style == "outward" else x + step
            end = x + step if style == "outward" else x
            head = 9 if start > end else -9
            svg += path(
                f"M{start} 2H{end}m{head}-7L{end} 2l{head} 7", stroke=ACCENT, width=4
            )
    return place(svg, scale=0.91)


def array():
    # Rows represent triangles. First and last rows share the same indices.
    out = ""
    for i, row in enumerate(((0, 1, 2), (0, 3, 1), (0, 2, 3), (1, 3, 2), (0, 1, 2))):
        y = i * 26 - 52
        repeated = i in (0, 4)
        out += box(
            -80,
            y - 11,
            160,
            22,
            "#fff1e5" if repeated else "white",
            ACCENT if repeated else EDGE,
        )
        for j, num in enumerate(row):
            out += text(46 * j - 46, y + 6, num, 18, ACCENT if repeated else MUTED)
    return out


def budget():
    return text(0, -24, "8 attempts left", 24) + "".join(
        box(-143 + i * 37, -2, 27, 32, ACCENT, ACCENT, 4) for i in range(8)
    )


def collar(bore):
    rim = path("M-96-24V24C-96 59 96 59 96 24V-24Z", "#c3d5d8", MUTED)
    for x in (-75, -45, 0, 45, 75):
        y = round(26 * (1 - (x / 96) ** 2) ** 0.5 - 24)
        rim += path(f"M{x} {y}v47", stroke="#91a9ad", width=1.6)

    def ellipse(rx, ry, y, fill, stroke):
        return f'<ellipse cx="0" cy="{y}" rx="{rx}" ry="{ry}" fill="{fill}" stroke="{stroke}" stroke-width="2.5"/>'

    rim += ellipse(96, 26, -24, PALE, MUTED)
    if bore:
        rim += ellipse(38, 13, -24, INK, ACCENT)
        rim += path("M-32-17C-17-27 17-27 32-17Q0-5-32-17Z", "white", ACCENT, 1)
    else:
        rim += ellipse(38, 13, -24, "url(#hatch)", ACCENT)
    return rim


def cube(style="solid"):
    # Oblique projection, preserving the same vertices across both panels.
    svg = (
        path("M-59-25L-13-52L60-36L14-9Z", "#e7eeee", MUTED)
        + path("M-59-25L14-9V54L-59 38Z", "#d1dee0", MUTED)
        + path("M14-9L60-36V27L14 54Z", "#aac1c7", MUTED)
    )
    if style == "tri":
        svg += path("M-59-25L14 54L60-36L-59-25", stroke=ACCENT, width=2.7)
    if style in ("paint", "uv"):
        svg += path("M-59-25L14-9V54L-59 38Z", "#f3b5a5", MUTED)
        svg += path("M14-9L60-36V27L14 54Z", "#9ec2eb", MUTED)
    if style in ("grid", "uv"):
        svg += path(
            "M-22-17V46M-59 6L14 22L60-5M37-22V40M-36-38L37-22M-22-17L24-44",
            stroke=MUTED,
            width=1.5,
        )
    return svg


def assembly(count=5):
    svg = ""
    for i in range(count):
        svg += place(cube(), (i - (count - 1) / 2) * 61, 0, 0.47)
    if count == 6:
        svg += dot(152, -46, 9, "white", ACCENT) + place(tick(0, 0), 152, -46, 0.62)
    return svg


def boolean(style):
    # A section shows where the cutter enters the stock.
    solid = "M-115-38H-4V12H65V58H-115Z"
    if style == "difference":
        return path(solid, PALE, MUTED) + path("M-4-38V12H65", stroke=ACCENT, width=5)
    return (
        box(-115, -38, 180, 96, PALE, MUTED, 0)
        + box(-4, -59, 120, 71, "white", ACCENT, 0)
        + path(
            "M-4-38H65V12H-4Z",
            "url(#hatch)" if style == "inspect" else "#fde4d5",
            ACCENT,
        )
    )


def swatches():
    parts = ""
    for i in range(6):
        x, y = -120 + (i % 3) * 54, -46 + (i // 3) * 50
        parts += box(x, y, 43, 40, PALE, ACCENT, 2)
        parts += path(f"M{x} {y}l43 40", stroke=ACCENT, width=1.4)
    return parts + dot(93, -22, 16, "#cd5b49") + dot(93, 24, 16, "#4478ad")


def script():
    return file_icon("PY") + path(
        "M-13 49l-5-5l5-5M-4 49l5-10 M10 39l5 5l-5 5", stroke=MUTED
    )


def examples():
    """Pairs of (heading, graphic, measured result), in tool reference order."""
    group = "CAD export"
    yield (
        "mesh_check",
        group,
        (
            side("Drawing", plate(False), "Required spacing"),
            side("Exported STL", plate(True), "0.50 mm over target · check fails"),
        ),
    )
    yield (
        "mesh_glb_audit",
        "Static GLB",
        (
            side(
                "Original indices",
                annotated(file_icon("GLB"), "115,504", "Boundary edges"),
                "TRELLIS.2 · an_elephant",
            ),
            side(
                "Same positions grouped",
                list_icon(["0 boundary edges", "648 non-manifold edges", "100 repeated faces"]),
                "Inspect before welding",
            ),
        ),
    )
    yield (
        "mesh_auto_repair",
        "Auto repair",
        (
            side(
                "Input mesh",
                annotated(shell("marked"), "5 faces", "1 repeated triangle"),
                "The original stays intact",
            ),
            side(
                "Reopened copy",
                annotated(shell("patch"), "4 faces", "No duplicate triangles"),
                "Verified copy + offline report",
            ),
        ),
    )
    yield (
        "mesh_fix",
        group,
        (
            side(
                "Original solid",
                annotated(shell("marked"), "Reversed face", "Winding conflict"),
                "Keep the original session",
            ),
            side(
                "Cleanup and orientation",
                fork("Original ID", "Candidate ID"),
                "Compare both sessions",
            ),
        ),
    )
    yield (
        "mesh_deliver",
        group,
        (
            side(
                "Ready candidate",
                annotated(shell("patch"), "Reviewed", "Version selected"),
                "Choose a fresh STL path",
            ),
            side(
                "Saved output",
                annotated(file_icon("STL"), "Read back", "Decoded fingerprint"),
                "Check the stored geometry",
            ),
        ),
    )

    group = "Preview and approval"
    yield (
        "mesh_open",
        group,
        (
            side(
                "Local mesh",
                annotated(file_icon("OBJ"), "5 vertices", "5 triangles"),
                "Read the original geometry",
            ),
            side(
                "New session",
                revision(0, "Baseline", "Session ID issued"),
                "Inspect before editing",
            ),
        ),
    )
    yield (
        "mesh_inspect",
        group,
        (
            side("Closed silhouette", shell(), "Tetrahedron"),
            side(
                "Indexed topology",
                annotated(shell("marked"), "1 duplicate", "3 non-manifold edges"),
                "Hatching marks the repeated face",
            ),
        ),
    )
    yield (
        "mesh_propose",
        group,
        (
            side(
                "Committed · revision 0",
                shell("marked") + dot(112, -34, 6, "white", ACCENT, 3),
                "5 vertices · 5 triangles",
            ),
            side("Cleanup preview", shell("patch"), "4 vertices · 4 triangles"),
        ),
    )
    yield (
        "mesh_reject",
        group,
        (
            side("Pending cleanup", fork("Baseline", "Preview"), "No change committed"),
            side(
                "Preview discarded",
                revision(0, "Baseline", "Same fingerprint"),
                "Original 5 triangles retained",
            ),
        ),
    )
    yield (
        "mesh_accept",
        group,
        (
            side(
                "Fresh proposal",
                revision(0, "Pending", "Clean up the mesh"),
                "5 committed triangles",
            ),
            side(
                "Accepted",
                revision(1, "4 triangles", "0 duplicates"),
                "Review still required",
            ),
        ),
    )
    yield (
        "mesh_export",
        group,
        (
            side(
                "Approved review copy",
                revision(1, "Workspace", "4 triangles"),
                "Save to a new path",
            ),
            side(
                "Reopened OBJ",
                annotated(file_icon("OBJ"), "Match", "Same fingerprint"),
                "Review copy of revision 1",
            ),
        ),
    )
    yield (
        "mesh_undo",
        group,
        (
            side("Cleaned · revision 1", shell("patch"), "4 triangles"),
            side(
                "Restored · revision 2",
                shell("marked") + dot(112, -34, 6, "white", ACCENT, 3),
                "5 triangles · original fingerprint",
            ),
        ),
    )
    yield (
        "mesh_trace",
        group,
        (
            side(
                "Another client",
                revision(2, "Reconnected", "After undo"),
                "Read the session history",
            ),
            side("Recorded decisions", history(), "6 events in order"),
        ),
    )
    yield (
        "blender_open",
        group,
        (
            side(
                "Saved scene",
                annotated(file_icon(".blend"), "Inspection part", "Selected object"),
                "Read the named mesh",
            ),
            side("Preview · revision 0", shell("inward"), "1 inward-facing shell"),
        ),
    )
    yield (
        "blender_copy",
        group,
        (
            side("Original object", shell("inward"), "1 inward-facing shell"),
            side(
                "New Blender scene",
                place(shell("inward"), -96) + place(shell("outward"), 96),
                "Original + corrected copy · UV kept",
            ),
        ),
    )

    group = "Inspection and repair"
    yield (
        "mesh_file_inspect",
        group,
        (
            side("NumPy triangle indices", array(), "5 rows · 1 repeated triangle"),
            side(
                "File report",
                annotated(shell("marked"), "1 duplicate", "3 non-manifold edges"),
                "No input changes",
            ),
        ),
    )
    yield (
        "mesh_capabilities",
        group,
        (
            side(
                "Selected backend",
                annotated(cube("tri"), "NumPy", "Which edits can run?"),
                "Request operation schemas",
            ),
            side(
                "Available operations",
                list_icon(("clean", "orient", "remove_loose_geometry")),
                "3 parameter definitions",
            ),
        ),
    )
    yield (
        "mesh_repair",
        group,
        (
            side("Input file", shell("marked"), "5 faces · 1 duplicate"),
            side(
                "Cleanup output",
                shell("patch"),
                "4 faces · 0 duplicates · needs_review",
            ),
        ),
    )
    yield (
        "mesh_session_open",
        group,
        (
            side(
                "Local NPZ",
                annotated(file_icon("NPZ"), "3 faces", "One triangle missing"),
                "Open the tetrahedral shell",
            ),
            side("Baseline · revision 0", shell("open"), "3 boundary edges"),
        ),
    )
    yield (
        "mesh_session_inspect",
        group,
        (
            side(
                "Parent session",
                annotated(shell("open"), "Revision 0", "3 open edges"),
                "Check the remaining budget",
            ),
            side("Available edits", budget(), "No operation consumed"),
        ),
    )
    yield (
        "mesh_elements",
        group,
        (
            side("Boundary query", shell("open"), "One triangular opening"),
            side("Vertex indices", shell("loop"), "Ordered loop [0, 2, 3]"),
        ),
    )
    yield (
        "mesh_apply",
        group,
        (
            side("Open shell", shell("open"), "3 faces · 3 open edges"),
            side("Fill holes", shell("patch"), "4 faces · 0 open edges"),
        ),
    )
    yield (
        "mesh_apply_batch",
        group,
        (
            side(
                "Revision 4",
                annotated(shell("open"), "Restored shell", "3 open edges"),
                "Batch two edits",
            ),
            side(
                "Revision 5",
                chain("Fill holes", "Orient", "Commit"),
                "1 revision · 0 open edges",
            ),
        ),
    )
    yield (
        "mesh_explore",
        group,
        (
            side(
                "Patched shell",
                annotated(shell("patch"), "Planner", "Two decisions"),
                "Evaluate the candidate",
            ),
            side(
                "Recorded run", chain("Verify", "Review"), "Stopped at request_review"
            ),
        ),
    )

    group = "Branches and recovery"
    yield (
        "mesh_branch",
        group,
        (
            side(
                "Only parent",
                annotated(shell("open"), "Revision 0", "Open shell"),
                "Preserve this state",
            ),
            side(
                "Forked sessions",
                fork("Parent · r0", "Child · r0"),
                "Same mesh · shared budget",
            ),
        ),
    )
    yield (
        "mesh_compare",
        group,
        (
            side("Parent inspection", shell("open"), "3 open edges"),
            side("Patched branch", shell("patch"), "0 open edges · ranked higher"),
        ),
    )
    yield (
        "mesh_restore",
        group,
        (
            side(
                "Child · revision 2",
                annotated(shell("patch"), "Closed", "Select revision 0"),
                "Return to the earlier opening",
            ),
            side(
                "Child · revision 3",
                annotated(shell("open"), "Open again", "History retained"),
                "Revision 2 is still recorded",
            ),
        ),
    )
    yield (
        "mesh_set_backend",
        group,
        (
            side(
                "NumPy",
                revision(0, "Child session", "Existing edit budget"),
                "Switch the geometry backend",
            ),
            side(
                "Blender",
                revision(1, "Reinspected", "Budget carried over"),
                "Same session",
            ),
        ),
    )
    yield (
        "mesh_sessions_list",
        group,
        (
            side(
                "Reconnected client",
                annotated(file_icon("ID"), "Workspace", "Read session records"),
                "Find the fork",
            ),
            side(
                "Session lineage",
                fork("Parent", "Child"),
                "2 entries · revisions included",
            ),
        ),
    )
    yield (
        "mesh_operation_status",
        group,
        (
            side(
                "New operation ID",
                annotated(
                    dot(0, 0, 44, "white", ACCENT) + text(0, 13, "?", 40, ACCENT),
                    "Unknown",
                    "No stored response",
                ),
                "Submit the keyed edit",
            ),
            side(
                "Same operation ID",
                revision(2, "Completed", "Response recovered"),
                "No duplicate edit",
            ),
        ),
    )

    group = "Verification and export"
    yield (
        "mesh_observe",
        group,
        (
            side("Before patching", shell("observed"), "3 highlighted polygons"),
            side("Matched camera", shell(), "0 highlighted polygons"),
        ),
    )
    yield (
        "mesh_verify",
        group,
        (
            side("Inner rims capped", collar(False), "Closed · genus 0 · fails"),
            side("Both walls bridged", collar(True), "Closed · genus 1 · passes"),
        ),
    )
    yield (
        "mesh_review",
        group,
        (
            side(
                "Revision 2",
                revision(2, "Pending", "No reviewer judgment"),
                "Await a human decision",
            ),
            side(
                "Decision attached",
                annotated(
                    dot(0, 0, 44, "white", ACCENT) + place(tick(0, 0), scale=2.4),
                    "Approved",
                    "Reviewer note saved",
                ),
                "Geometry verdict unchanged",
            ),
        ),
    )
    yield (
        "mesh_finalize",
        group,
        (
            side(
                "Requirements",
                annotated(shell("patch"), "Closed shell", "1 component"),
                "Check the patched branch",
            ),
            side(
                "Delivery evidence",
                list_icon(("Geometry passes", "Shape sampled", "Review required")),
                "Final verdict · needs_review",
            ),
        ),
    )
    yield (
        "mesh_session_export",
        group,
        (
            side(
                "Revision 2",
                annotated(shell("patch"), "4 faces", "Review export allowed"),
                "Write a new file",
            ),
            side(
                "Reopened NPZ",
                annotated(file_icon("NPZ"), "Match", "Same fingerprint"),
                "Export scope · candidate_only",
            ),
        ),
    )
    yield (
        "mesh_export_trajectory",
        group,
        (
            side(
                "Workspace history", fork("Parent", "Branch"), "2 sessions · 10 events"
            ),
            side(
                "Portable archive",
                annotated(file_icon("ZIP"), "2 snapshots", "Observation PNG"),
                "Includes edits and lineage",
            ),
        ),
    )
    yield (
        "mesh_benchmark",
        group,
        (
            side("NumPy fixture", shell(), "healthy_tetra"),
            side(
                "Expected behavior",
                annotated(
                    dot(0, 0, 46, "white", ACCENT, 3) + text(0, 10, "1/1", 29, ACCENT),
                    "Case passed",
                    "Valid geometry kept",
                ),
                "Mesh verdict · needs_review",
            ),
        ),
    )

    group = "Blender scenes and builds"
    yield (
        "blender_import_asset",
        group,
        (
            side("Standalone OBJ", collar(True), "Repaired hollow collar"),
            side(
                "New Blender scene",
                annotated(file_icon(".blend"), "1 mesh", "576 polygons"),
                "Bore preserved",
            ),
        ),
    )
    yield (
        "blender_scene_info",
        group,
        (
            side("Assembly", file_icon(".blend"), "Inspect saved objects"),
            side("5 mesh objects", assembly(), "Includes ClosedCube and Cutter"),
        ),
    )
    yield (
        "blender_open_object",
        group,
        (
            side("ClosedCube", cube(), "6 quad faces"),
            side(
                "Advanced session · revision 0",
                cube("tri"),
                "8 vertices · 12 triangles",
            ),
        ),
    )
    yield (
        "blender_apply_candidate",
        group,
        (
            side("Original scene", assembly(), "5 mesh objects"),
            side(
                "New scene · 6 mesh objects", assembly(6), "ClosedCube_Repaired added"
            ),
        ),
    )
    yield (
        "blender_inspect_interactions",
        group,
        (
            side("Two objects · section", boolean("overlap"), "Possible overlap"),
            side(
                "Candidates for inspection",
                annotated(
                    place(boolean("inspect"), scale=0.75),
                    "1 object pair",
                    "15 triangle pairs",
                ),
                "Intersections remain unverified",
            ),
        ),
    )
    yield (
        "blender_combine_objects",
        group,
        (
            side("Operands · section", boolean("overlap"), "ClosedCube minus Cutter"),
            side(
                "Boolean difference · section",
                boolean("difference"),
                "Notched · 9 polygons",
            ),
        ),
    )
    yield (
        "blender_audit_attributes",
        group,
        (
            side("AttributeSource", cube("paint"), "Inspect UVs and materials"),
            side(
                "SourceUV · chart inventory",
                swatches(),
                "6 charts · 12 UV seams · 2 slots",
            ),
        ),
    )
    yield (
        "blender_transfer_attributes",
        group,
        (
            side("Retopology target", cube("grid"), "0 UV layers · 0 material slots"),
            side(
                "Copy · 96 corners mapped",
                cube("uv"),
                "SourceUV · 2 slots · review needed",
            ),
        ),
    )
    yield (
        "blender_live_result",
        group,
        (
            side(
                "Live bridge",
                annotated(file_icon("ID"), "Request ID", "Scene query submitted"),
                "Look up the response",
            ),
            side("Recovered result", assembly(), "Original 5-object scene"),
        ),
    )
    yield (
        "mesh_build_from_code",
        group,
        (
            side(
                "Explicit opt-in",
                annotated(script(), "Blender Python", "Trusted code only"),
                "Code execution enabled",
            ),
            side("Completed build", assembly(), "5 meshes · build ID and source hash"),
        ),
    )
    yield (
        "mesh_builds_list",
        group,
        (
            side(
                "New workspace",
                annotated(file_icon("ID"), "0 builds", "Empty build history"),
                "Run the assembly build",
            ),
            side(
                "Saved history",
                annotated(file_icon(".blend"), "1 build", "Completed · ID listed"),
                "Ready for lookup",
            ),
        ),
    )
    yield (
        "mesh_read_build",
        group,
        (
            side(
                "Known build",
                annotated(file_icon("ID"), "Build ID", "Look up saved source"),
                "Read the script",
            ),
            side(
                "Returned Python",
                annotated(script(), "1,886 characters", "Exact source match"),
                "No code execution",
            ),
        ),
    )


def cards():
    result = {}
    for name, group, pair in examples():
        if name in result:
            raise ValueError(f"Duplicate example for {name}")
        result[name] = card(name, group, *pair)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check", action="store_true", help="Check existing images without writing"
    )
    args = parser.parse_args()
    generated = cards()
    if not args.check:
        OUTPUT.mkdir(parents=True, exist_ok=True)
    for name, svg in generated.items():
        target = OUTPUT / f"{name}.svg"
        if args.check:
            if not target.exists() or target.read_text(encoding="utf-8") != svg:
                raise SystemExit(f"Stale image: {target.name}")
        else:
            target.write_text(svg, encoding="utf-8", newline="\n")
    print(f"{len(generated)} tool diagrams")


if __name__ == "__main__":
    main()
