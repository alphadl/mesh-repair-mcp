"""Regenerate the README illustration using the demo's actual input and export.

Install the repository, then run python scripts/draw_case.py.
"""

from collections import Counter
from math import sqrt
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree.ElementTree import Element, SubElement, indent, tostring

from agentic_mesh.geometry import inspect
from agentic_mesh.io import load_mesh
from agentic_mesh.workflow import demo


def add(parent, tag, **attributes):
    return SubElement(
        parent, tag, {k.replace("_", "-"): str(v) for k, v in attributes.items()}
    )


def label(parent, x, y, text, size, color="#203F45", weight=400):
    node = add(parent, "text", x=x, y=y, font_size=size, fill=color, font_weight=weight)
    node.text = text


def project(point):
    # Orthographic camera axes. u and v are perpendicular unit vectors.
    x, y, z = point
    u = (2 * x + y) / sqrt(5)
    v = (x - 2 * y + 3 * z) / sqrt(14)
    depth = (3 * x - 6 * y - 5 * z) / sqrt(70)
    return u, v, depth


def panel(root, left, heading, mesh):
    group = add(root, "g", transform=f"translate({left} 0)")
    stats = inspect(mesh)
    label(group, 26, 43, heading, 24, weight=650)
    label(
        group,
        26,
        70,
        f"{stats['vertices']} vertices   /   {stats['triangles']} triangles",
        17,
    )

    projected = [project(point) for point in mesh.points]
    page = [(48 + 108 * u, 199 - 108 * v) for u, v, _ in projected]
    multiplicity = Counter(tuple(sorted(face)) for face in mesh.triangles)

    # Draw each physical triangle once. The hatch encodes its indexed multiplicity.
    def depth(face):
        return sum(projected[i][2] for i in face) / 3

    for face in sorted(multiplicity, key=depth):
        polygon = " ".join(f"{page[i][0]:.2f},{page[i][1]:.2f}" for i in face)
        a, b, c = [mesh.points[i] for i in face]
        color = "#CEF0E7" if a[2] == b[2] == c[2] else "#7AB2B3"
        add(
            group,
            "polygon",
            points=polygon,
            fill=color,
            stroke="#274C51",
            stroke_width=2.2,
            stroke_linejoin="round",
        )
        if multiplicity[face] > 1:
            add(group, "polygon", points=polygon, fill="url(#repeated)")

    used = {i for face in mesh.triangles for i in face}
    for i, (x, y) in enumerate(page):
        if i in used:
            add(group, "circle", cx=f"{x:.2f}", cy=f"{y:.2f}", r=3.2, fill="#234D53")
        else:
            add(
                group,
                "circle",
                cx=f"{x:.2f}",
                cy=f"{y:.2f}",
                r=8.5,
                stroke="#A04928",
                fill="none",
                stroke_width=1.8,
            )
            add(group, "circle", cx=f"{x:.2f}", cy=f"{y:.2f}", r=3, fill="#A04928")

    duplicates, unused = stats["duplicate_faces"], stats["unused_vertices"]
    label(
        group,
        26,
        296,
        f"Duplicate triangles: {duplicates}     Unused vertices: {unused}",
        16,
    )


def render(before, after):
    root = Element(
        "svg",
        {
            "xmlns": "http://www.w3.org/2000/svg",
            "viewBox": "0 0 820 398",
            "font-family": "Arial, Helvetica, sans-serif",
            "role": "img",
            "aria-labelledby": "title description",
        },
    )
    add(
        root, "title", id="title"
    ).text = "The first repair: input and selected candidate"
    add(root, "desc", id="description").text = (
        "Side-by-side orthographic views of the same tetrahedron. The hatched face occurs twice "
        "at the same coordinates in the input. The ring marks an unused vertex. Both are removed, "
        "leaving four vertices and four triangles. Self-intersection has not been tested."
    )
    defs = add(root, "defs")
    pattern = add(
        defs, "pattern", id="repeated", patternUnits="userSpaceOnUse", width=8, height=8
    )
    add(
        pattern,
        "path",
        d="M-2 2L2 -2 M0 8L8 0 M6 10L10 6",
        stroke="#8E492E",
        stroke_width=1.25,
        fill="none",
    )
    add(root, "rect", width=820, height=398, rx=10, fill="#F7FAF8")
    add(root, "line", x1=410, x2=410, y1=21, y2=308, stroke="#BBCCCA")
    panel(root, 0, "Input surface", before)
    panel(root, 410, "Selected candidate", after)
    add(root, "line", x1=26, x2=794, y1=320, y2=320, stroke="#BBCCCA")
    label(
        root,
        26,
        349,
        "Hatching marks a duplicate at identical coordinates. The ring marks an unused vertex.",
        16,
    )
    label(
        root,
        26,
        375,
        "Both views use the same projection and scale. Self-intersection remains unverified.",
        16,
        color="#4E6568",
    )
    indent(root, space="  ")
    return tostring(root, encoding="unicode") + "\n"


def main():
    target = (
        Path(__file__).resolve().parents[1] / "docs" / "images" / "first-repair.svg"
    )
    with TemporaryDirectory() as scratch:
        run = Path(scratch) / "case"
        demo(run)
        before, after = load_mesh(run / "input.obj"), load_mesh(run / "candidate.obj")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(render(before, after), encoding="utf-8")
    print(target)


if __name__ == "__main__":
    main()
