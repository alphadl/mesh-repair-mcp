"""Compile a small, fully consumed drawing grammar without inspecting a mesh."""

from __future__ import annotations

from decimal import Decimal
from math import dist, isclose
import re

from .acceptance import freeze_contract
from .models import RepairPolicy

# Every capture is a number. Deliberately exclude exponents, grouped digits,
# arithmetic, approximations and ranges. Only center coordinates may be signed.
_NUMBER = r"(?:[0-9]{1,12}(?:\.[0-9]{1,12})?|\.[0-9]{1,12})(?![0-9]|\.[0-9])"
_MM = r"(?:mm|毫米|millimet(?:er|re)s?)"
_LENGTH = rf"({_NUMBER})(?: *{_MM})?"
_XY = rf"\( *([+-]?{_NUMBER}) *, *([+-]?{_NUMBER}) *\)(?: *{_MM})?"
_EQ = r" *(?:=|:|为|是|of |is )? *"
_DIA = r"(?:直径|孔径|ø|⌀|φ|diameter)"
_AXIS_SEPARATOR = r" *,? *"
_PLATE = r"(?: *(?:的 *(?:安装板|板)|安装板|板|(?:mounting )?plate))?"
_OPEN = re.compile(
    r"^(?:(?:请)?(?:帮我)?(?:生成|创建|制作|检查|设计|做)(?:一[个块])? *"
    r"|(?:please )?(?:make |generate |check |create |design )?(?:an? )?)"
)
_CLOSE = re.compile(r" *,? *完成后自动验收$")
_JOIN = re.compile(r" *(?:[,;。]|\.(?= ))? *(?:(?:with|and) |带有?)?")
_PUNCTUATION = str.maketrans("，、；：（）−×", ",,;:()-x")

# Match from the cursor, including any commas inside dimensions and coordinate
# pairs. Never scan ahead for a convenient substring after an unknown token.
_RULES = [
    ("units", rf"(?:units?|单位){_EQ}{_MM}"),
    (
        "size",
        rf"(?:(?:dimensions?|尺寸){_EQ})?{_LENGTH} *x *{_LENGTH} *x *{_LENGTH}{_PLATE}",
    ),
    (
        "size",
        rf"(?:长(?:度)?|length){_EQ}{_LENGTH}{_AXIS_SEPARATOR}(?:宽(?:度)?|width){_EQ}{_LENGTH}"
        rf"{_AXIS_SEPARATOR}(?:高(?:度)?|厚(?:度)?|height|thickness){_EQ}{_LENGTH}{_PLATE}",
    ),
    (
        "bores",
        rf"(?:两|2)个? *(?:{_DIA}{_EQ}{_LENGTH} *的? *)?(?:圆形|圆)?通孔",
    ),
    (
        "bores",
        rf"(?:two|2) +(?:(?:{_DIA}{_EQ})?{_LENGTH} *(?:diameter )?)?"
        r"(?:round )?through[- ]holes",
    ),
    (
        "unspecified",
        rf"(?:两|2)个? *(?:{_DIA}{_EQ}{_LENGTH} *的? *)?(?:圆形|圆)?孔",
    ),
    (
        "unspecified",
        rf"(?:two|2) +(?:(?:{_DIA}{_EQ})?{_LENGTH} *(?:diameter )?)?holes",
    ),
    ("diameter", rf"(?:of |each )?{_DIA}{_EQ}{_LENGTH}"),
    (
        "centers",
        rf"(?:(?:孔(?:中)?心(?:坐标)?|中心(?:坐标)?)(?:分别)?"
        rf"|(?:xy )?cent(?:er|re)(?:s|ed)?(?: at)?|at){_EQ}"
        rf"{_XY} *(?:和|与|及|,|and ) *{_XY}",
    ),
    ("spacing", rf"(?:孔(?:中心|心|间)?距|(?:hole )?spacing){_EQ}{_LENGTH}"),
    ("spacing", rf"{_LENGTH} +apart"),
    (
        "tolerance",
        rf"(?:公差|统一公差|误差(?:不能超过|不超过|≤)|(?:global )?tolerance)"
        rf"{_EQ}(?:(?:±|\+/-) *)?{_LENGTH}",
    ),
]
_RULES = [(key, re.compile(pattern)) for key, pattern in _RULES]


def _parse(text):
    body = " ".join(text.lower().translate(_PUNCTUATION).split()).removesuffix("。")
    body = _OPEN.sub("", _CLOSE.sub("", body.removesuffix(".")))
    fields = {}
    pos = 0
    while pos < len(body):
        if pos:
            pos = _JOIN.match(body, pos).end()
        for key, rule in _RULES:
            match = rule.match(body, pos)
            if match:
                if key in fields:
                    return None
                values = [Decimal(v) for v in match.groups() if v is not None]
                # Reject numbers whose nominal value would change on JSON round trip.
                if any(Decimal(str(float(v))) != v for v in values):
                    return None
                fields[key] = list(map(float, values))
                pos = match.end()
                break
        else:
            return None
    return fields


def extract_requirements(text: str) -> dict:
    """Return explicit millimetre checks, or questions with no usable contract.

    Accept XYZ dimensions and one global absolute tolerance. Optional holes
    are a pair of equal round Z through-bores with specified XY coordinates.
    """
    if not isinstance(text, str):
        raise TypeError("Provide the drawing request as text.")
    questions = []
    zh = bool(re.search(r"[\u4e00-\u9fff]", text[:2048]))

    def ask(en, cn):
        questions.append(cn if zh else en)

    def review():
        return dict(
            status="needs_review", acceptance={}, questions=questions, units=None
        )

    facts = _parse(text) if len(text) <= 2048 else None
    if facts is None:
        ask(
            "Some wording is unsupported or repeated. Restate each requirement once or supply a reviewed JSON drawing.",
            "有无法识别或重复的要求。请逐项明确说明一次，或提供已核对的 JSON 图纸要求。",
        )
        return review()

    if not re.search(_MM, text.lower()):
        ask("Specify all lengths in mm.", "请明确所有长度的单位为毫米。")
    size = facts.get("size", [])
    if not size or min(size) <= 0:
        ask(
            "Specify positive X, Y and Z dimensions.",
            "请给出正的长、宽、高（X、Y、Z）尺寸。",
        )
    if "tolerance" not in facts:
        ask(
            "Specify one absolute tolerance for all checks.",
            "请给出适用于所有检查项的统一绝对公差。",
        )
    has_holes = any(
        k in facts for k in ("bores", "unspecified", "centers", "diameter", "spacing")
    )
    if has_holes:
        if "bores" not in facts or "unspecified" in facts:
            ask(
                "Confirm two round through holes along Z.",
                "请确认是否为两个沿 Z 轴的圆形通孔。",
            )
        if "centers" not in facts:
            ask(
                "Specify both XY hole centers in the model coordinates.",
                "请给出两个孔心在模型坐标系中的 XY 坐标。",
            )
        diameters = (
            facts.get("bores", [])
            + facts.get("unspecified", [])
            + facts.get("diameter", [])
        )
        if len(diameters) != 1 or diameters[0] <= 0:
            ask(
                "Specify one positive diameter for both holes.",
                "请给出两个通孔共用的唯一正直径。",
            )
    if questions:
        return review()

    tolerance = facts["tolerance"][0]
    checks = {"expected_dimensions": size, "dimension_tolerance": tolerance}
    if has_holes:
        xy = facts["centers"]
        centers = [xy[:2], xy[2:]]
        distance = dist(*centers)
        diameter = diameters[0]
        if distance <= diameter or any(
            abs(xy[i] - xy[i + 2]) + diameter >= size[i] for i in (0, 1)
        ):
            ask(
                "Check the hole centers, diameter and plate size. The bores must be separate and fit inside the plate.",
                "请核对孔心、直径和板件尺寸。两个通孔应相互分离并位于板件内部。",
            )
        checks["expected_holes"] = [
            {"center": center, "diameter": diameter, "tolerance": tolerance}
            for center in centers
        ]
        if "spacing" in facts:
            target = facts["spacing"][0]
            if not isclose(distance, target, rel_tol=1e-15):
                ask(
                    "The stated spacing conflicts with the XY centers. Which nominal values are correct?",
                    "孔距与两个孔心的坐标不一致，请核对图纸标称值。",
                )
            checks["expected_hole_spacing"] = {
                "distance": target,
                "tolerance": tolerance,
            }
    if questions:
        return review()
    # Validate with the same schema used for delivery. Do not emit its defaults.
    freeze_contract(checks, RepairPolicy(require_closed=True))
    return dict(status="ready", acceptance=checks, questions=[], units="mm")
