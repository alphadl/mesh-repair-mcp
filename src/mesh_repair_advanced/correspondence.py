"""Decide whether face-corner attributes can follow a repaired polygon mesh."""

from collections.abc import Iterable, Sequence


def triangle_orientation(original: Sequence[int], repaired: Sequence[int]) -> int:
    """Return +1 for a cyclic permutation, -1 for reversal, or 0 for new indices."""
    a, b, c = original
    face = tuple(repaired)
    if face in ((a, b, c), (b, c, a), (c, a, b)):
        return 1
    if face in ((a, c, b), (c, b, a), (b, a, c)):
        return -1
    return 0


def polygon_flips(
    original_faces, repaired_faces, polygon_ids: Iterable[int]
) -> list[int] | None:
    """Recover whole-polygon flips if every tessellated triangle agrees.

    Face rows must retain their original correspondence. A mixed flip within
    one polygon cannot be applied while retaining its corner-domain channels.
    """
    orientations: dict[int, int] = {}
    for original, repaired, polygon in zip(
        original_faces, repaired_faces, polygon_ids, strict=True
    ):
        sign = triangle_orientation(original, repaired)
        if sign == 0 or orientations.setdefault(polygon, sign) != sign:
            return None
    return [polygon for polygon, sign in orientations.items() if sign < 0]
