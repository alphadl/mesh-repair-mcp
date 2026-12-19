"""Render the illustrated plate workflow in the README.

Run python scripts/draw_cad_demo.py with Pillow >= 10 and Arial, DejaVu Sans
or Liberation Sans installed. Dimensions follow examples/cad_plate.py. This
illustration shows the designer adjusting the CAD source between checks.
"""

from functools import lru_cache
from math import cos, pi, radians, sin, sqrt
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont


OUTPUT = Path(__file__).resolve().parents[1] / "docs/images/cad-plate.gif"
W, H, S = 1120, 550, 3
SCALE, AZIMUTH, ELEVATION = 8.3, radians(23), radians(38)
PAPER, INK, MUTED = "#f7fafb", "#163341", "#506976"
TEAL, AMBER, BLUE = "#027564", "#b73e0a", "#175ca0"
STEPS = ("Inspect STL", "Locate offset", "Edit CAD source", "Recheck STL")
TITLES = (
    "Check the hole spacing",
    "The right hole is 0.50 mm off",
    "Move the right hole in CAD",
    "Both hole positions pass",
)


@lru_cache(None)
def font(size, bold):
    for regular, heavy in (
        ("Arial.ttf", "Arial Bold.ttf"),
        ("DejaVuSans.ttf", "DejaVuSans-Bold.ttf"),
        ("LiberationSans-Regular.ttf", "LiberationSans-Bold.ttf"),
    ):
        try:
            return ImageFont.truetype(heavy if bold else regular, S * size)
        except OSError:
            continue
    raise OSError("Install Arial, DejaVu Sans or Liberation Sans.")


def point(x, y):
    return round(x * S), round(y * S)


def label(draw, x, y, text, size=20, color=INK, bold=False, anchor="lm"):
    draw.text(point(x, y), text, color, font(size, bold), anchor=anchor)


def line(draw, xy, color, width=1):
    draw.line([point(x, y) for x, y in xy], color, round(S * width), joint="curve")


def circle(draw, x, y, r, color, outline=None, width=1):
    draw.ellipse(
        [point(x - r, y - r), point(x + r, y + r)],
        color,
        outline,
        width=round(width * S),
    )


def project(x, y, z=6):
    """Orthographic view, z up. Lengths in millimeters."""
    u = x * cos(AZIMUTH) - y * sin(AZIMUTH)
    depth = x * sin(AZIMUTH) + y * cos(AZIMUTH)
    return (
        355 + SCALE * u,
        290 - SCALE * (depth * sin(ELEVATION) + (z - 3) * cos(ELEVATION)),
    )


def plate(image, draw, right, accent):
    top = [project(x, y) for x, y in ((-30, 20), (-30, -20), (30, -20), (30, 20))]
    height = 6 * SCALE * cos(ELEVATION)
    bottom = [(x, y + height) for x, y in top]
    shadow = Image.new("L", image.size)
    ImageDraw.Draw(shadow).polygon([point(x + 3, y + 8) for x, y in bottom], 50)
    image.paste(INK, mask=shadow.filter(ImageFilter.GaussianBlur(8 * S)))
    for i, shade in enumerate(("#678999", "#90b1be")):
        side = [top[i], top[i + 1], bottom[i + 1], bottom[i]]
        draw.polygon([point(x, y) for x, y in side], shade)
        line(draw, side + [side[0]], INK, 1.5)
    draw.polygon([point(x, y) for x, y in top], "#d3e4eb")
    line(draw, top + [top[0]], INK, 1.5)
    line(draw, [(x, y + 2) for x, y in top[:3]], "#d9edf2", 1.2)
    for x in (-20, right):
        u, v = project(x, 0)
        # The lower rim is fully occluded at this elevation. Shade the
        # cylindrical wall along its projected diameter.
        a = 2.5 * SCALE
        b = a * sin(ELEVATION)
        for i in range(-int(a * S), int(a * S) + 1):
            s = i / (a * S)
            h = b * sqrt(1 - s * s)
            light = int(58 * (1 - s * s) * (1 - 0.7 * s))
            line(
                draw,
                [(u + i / S, v - h), (u + i / S, v + h)],
                (23 + light, 47 + light, 62 + light),
            )
        draw.ellipse([point(u - a, v - b), point(u + a, v + b)], outline=INK, width=S)
        if x > 0:
            draw.ellipse(
                [point(u - a - 5, v - b - 4), point(u + a + 5, v + b + 4)],
                outline=accent,
                width=3 * S,
            )
        for dx, dy in ((8, 0), (0, 8)):
            line(draw, [(u - dx, v - dy), (u + dx, v + dy)], "white", 1.25)

    # Dimension between bore centerlines, parallel to the plate's x axis.
    for x, direction in ((-20, 1), (right, -1)):
        line(draw, [project(x, 5), project(x, 14)], MUTED, 1.2)
        line(
            draw,
            [project(x, 12), project((right - 20) / 2 - 8.5 * direction, 12)],
            INK,
            1.4,
        )
        arrow = [
            project(x, 12),
            project(x + direction * 1.6, 11.3),
            project(x + direction * 1.6, 12.7),
        ]
        draw.polygon([point(*p) for p in arrow], INK)
    label(
        draw,
        *project((right - 20) / 2, 12),
        f"{right + 20:.2f} mm",
        21,
        accent,
        True,
        "mm",
    )


def detail(draw, right, accent, stage):
    cx, cy = 919, 184
    label(draw, cx, 44, "RIGHT HOLE   /   TOP VIEW", 16, MUTED, True, "mm")
    radius = 89
    actual = cx + (right - 20) * radius / 2.5
    circle(draw, actual, cy, radius, "#e2edf1", accent, 3)
    for dx, dy in ((1, 0), (0, 1)):
        line(
            draw,
            [(cx - 122 * dx, cy - 114 * dy), (cx + 122 * dx, cy + 114 * dy)],
            "#98b0bc",
        )
    # Dashed circle at nominal X and solid outline at the actual center.
    if right != 20:
        for start in range(0, 360, 10):
            draw.arc(
                [point(cx - radius, cy - radius), point(cx + radius, cy + radius)],
                start,
                start + 6,
                BLUE,
                2 * S,
            )
        circle(draw, cx, cy, 4, BLUE)
    circle(draw, actual, cy, 5, accent, "white", 1.25)
    for i, (name, value) in enumerate(
        (
            ("Target X", "20.00 mm"),
            ("Tolerance", "±0.05 mm"),
            ("CAD X" if stage == 2 else "Actual X", f"{right:.2f} mm"),
        )
    ):
        y = 342 + i * 47
        line(draw, [(759, y - 24), (1081, y - 24)], "#cfdce2")
        label(draw, 759, y, name, 20, BLUE if i == 0 else MUTED)
        label(draw, 1081, y, value, 21, accent if i == 2 else INK, True, "rm")


def frame(stage, right):
    accent = (INK, AMBER, BLUE, TEAL)[stage]
    image = Image.new("RGB", (W * S, H * S), PAPER)
    draw = ImageDraw.Draw(image)
    label(
        draw,
        37,
        31,
        "MESH REPAIR MCP   /   CAD EXAMPLE   /   60 × 40 × 6 mm   /   2 × Ø5 mm",
        16,
        MUTED,
        True,
    )
    label(draw, 36, 73, TITLES[stage], 33, accent, True)
    line(draw, [(718, 30), (718, 457)], "#c7d7de")
    plate(image, draw, right, accent)
    detail(draw, right, accent, stage)
    line(draw, [(37, 481), (1081, 481)], "#c7d7de")
    for i, (x, title) in enumerate(zip((53, 299, 560, 876), STEPS)):
        color = accent if i == stage else MUTED
        if i == stage:
            line(draw, [(x - 16, 481), (x + 166, 481)], color, 4)
        circle(draw, x, 515, 15, color if i == stage else PAPER, color, 1.35)
        label(
            draw, x, 515, str(i + 1), 16, "white" if i == stage else color, True, "mm"
        )
        label(draw, x + 27, 515, title, 19, color, i == stage)
    return image.resize((W, H), Image.Resampling.LANCZOS)


def main():
    frames = [frame(0, 20.5), frame(1, 20.5)]
    for i in range(17):
        frames.append(frame(2, 20 + 0.25 * (1 + cos(i * pi / 16))))
    frames.append(frame(3, 20))
    # Share a palette across frames to keep stationary edges still.
    keys = Image.new("RGB", (W, 4 * H))
    for i, img in enumerate((frames[0], frames[1], frames[10], frames[-1])):
        keys.paste(img, (0, i * H))
    palette = keys.quantize(256)
    images = [img.quantize(palette=palette, dither=Image.Dither.NONE) for img in frames]
    images[0].save(
        OUTPUT,
        save_all=True,
        append_images=images[1:],
        loop=0,
        duration=[1700, 2300, 600] + [90] * 15 + [550, 2500],
        optimize=False,
    )


if __name__ == "__main__":
    main()
