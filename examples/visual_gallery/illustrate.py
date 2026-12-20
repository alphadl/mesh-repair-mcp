"""Typeset measured orthographic projections as PNGs and a rotating case reel."""

import argparse
from functools import lru_cache
from pathlib import Path
import subprocess
from PIL import Image, ImageDraw, ImageFont
from pack import HERE, catalog

INK = "#163442"
ACCENTS = ("#ae481a", "#006e60")
SCALE = 2
REEL = (
    "missing-collar",
    "propeller-winding",
    "rippled-dome",
    "bell-reduction",
    "detached-fragments",
    "cap-opening",
)


@lru_cache(maxsize=100)
def font(size, bold=True, mono=False):
    # Prefer the same open fonts on Mac, Linux and Windows.
    name = "DejaVuSans" + ("Mono" if mono else "") + ("-Bold" if bold else "") + ".ttf"
    for path in [
        name,
        "Menlo.ttc" if mono else ("Arial Bold.ttf" if bold else "Arial.ttf"),
    ]:
        try:
            return ImageFont.truetype(path, size * SCALE)
        except OSError:
            pass
    return ImageFont.load_default(size * SCALE)


def sheet(case, path):
    w, h = 1040, 430
    image = Image.new("RGB", (w * SCALE, h * SCALE), "#f4f8f8")
    pen = ImageDraw.Draw(image)

    def label(x, y, txt, size, limit, color=INK, mono=False, anchor="lm"):
        while size > 12 and font(size, not mono, mono).getlength(txt) > limit * SCALE:
            size -= 1
        pen.text(
            (x * SCALE, y * SCALE),
            txt,
            fill=color,
            font=font(size, not mono, mono),
            anchor=anchor,
        )

    def rule(coords, color="#d3e1e4", width=1):
        pen.line(
            [v * SCALE for v in coords], fill=color, width=width * SCALE, joint="curve"
        )

    label(28, 35, case["title"], 30, 636)
    label(w - 28, 35, case["operation"], 20, 350, "#366070", True, "rm")
    rule([28, 66, w - 28, 66])
    rule([w // 2, 90, w // 2, h - 26])
    # Compute geometry at double resolution, with a common coordinate scale.
    width, height = 492 * SCALE, 281 * SCALE
    raw = subprocess.check_output(
        [
            "node",
            str(HERE / "snapshots.cjs"),
            str(path),
            str(width),
            str(height),
            str(SCALE),
        ]
    )
    stride = width * height * 4
    if len(raw) != 2 * stride:
        raise ValueError("Unexpected renderer output")
    for index, side in enumerate(("before", "after")):
        x = 260 + 520 * index
        panel = Image.frombytes(
            "RGBA", (width, height), raw[stride * index : stride * (index + 1)]
        )
        if not panel.getbbox():
            raise ValueError(f"Missing projection: {case['id']} {side}")
        image.paste(panel, (x * SCALE - width // 2, 74 * SCALE), panel)
        label(
            x,
            384,
            side.title() + "   /   " + case[side + "Label"],
            24,
            482,
            ACCENTS[index],
            anchor="mm",
        )
    pen.ellipse(
        [(499 * SCALE, 198 * SCALE), (541 * SCALE, 240 * SCALE)], fill="#e0ebeb"
    )
    rule([510, 219, 529, 219], "#325863", 2)
    rule([523, 212, 530, 219, 523, 226], "#325863", 2)
    return image.resize((w, h), Image.Resampling.LANCZOS)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--cases", type=Path, default=HERE / "cases")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    frames = {}
    for case in catalog(args.cases):
        slug = case["id"]
        page = sheet(case, args.cases / (slug + ".json"))
        page.save(args.output / (slug + ".png"), optimize=True)
        if slug in REEL:
            frames[slug] = page.quantize(160, dither=Image.Dither.NONE)
    slides = [frames[key] for key in REEL if key in frames]
    slides[0].save(
        args.output / "repairs.gif",
        save_all=True,
        append_images=slides[1:],
        duration=2700,
        loop=0,
        disposal=2,
    )


if __name__ == "__main__":
    main()
