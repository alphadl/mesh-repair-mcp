"""Write-policy and independent readback checks for GLB index review copies."""

from __future__ import annotations

from base64 import b64decode

import numpy as np

_WEBP = "EXT_texture_webp"


def _mime(image):
    if "uri" in image:
        return image["uri"][5 : image["uri"].index(";")]
    return image.get("mimeType")


def _webp_envelope(asset, image):
    """Check RIFF length and first chunk, without decoding image pixels."""
    if _mime(image) != "image/webp":
        return False
    if "uri" in image:
        raw = b64decode(image["uri"].partition(",")[2], validate=True)
    else:
        view = asset.header["bufferViews"][image["bufferView"]]
        start = view.get("byteOffset", 0)
        raw = asset.binary[start : start + view["byteLength"]]
    length = int.from_bytes(raw[4:8], "little") + 8
    # A bufferView may include padding added to align the next GLB view.
    if (not 20 < length <= len(raw) <= length + 3 or length % 2
            or any(byte not in (0, 32) for byte in raw[length:])):
        return False
    chunk = raw[12:16]
    size = int.from_bytes(raw[16:20], "little")
    end = 20 + size
    if end + size % 2 > length or (size % 2 and raw[end] != 0):
        return False
    if chunk == b"VP8 ":
        return size >= 10 and raw[23:26] == b"\x9d\x01\x2a"
    if chunk == b"VP8L":
        return size >= 5 and raw[20] == 0x2F
    # An extended header must have space for a following chunk.
    return chunk == b"VP8X" and size == 10 and end + 8 < length


def supported_extensions(asset):
    """Only texture-local WebP references can accompany an index rewrite.

    The parser has already bounded and resolved image indices and checked
    embedded image signatures. No image is decoded, transformed or fetched.
    """
    h = asset.header
    used, required = h.get("extensionsUsed", []), h.get("extensionsRequired", [])
    if used not in ([], [_WEBP]) or required not in ([], used):
        return False

    # An undeclared extension on e.g. an accessor might encode references to
    # triangle or corner IDs. Do not rely on extensionsUsed alone.
    textures = {id(t) for t in h.get("textures", [])}
    mismatches = {x["image"] for x in asset.image_mismatches}
    sources = set()
    stack = [h]
    while stack:
        obj = stack.pop()
        if isinstance(obj, list):
            stack.extend(obj)
        elif isinstance(obj, dict):
            if "extensions" in obj:
                extensions = obj["extensions"]
                if (
                    id(obj) not in textures
                    or not isinstance(extensions, dict)
                    or list(extensions) != [_WEBP]
                    or set(extensions[_WEBP]) != {"source"}
                    or ("source" not in obj and not required)
                ):
                    return False
                if "source" in obj:
                    fallback = obj["source"]
                    if fallback in mismatches or _mime(h["images"][fallback]) not in (
                        "image/png",
                        "image/jpeg",
                    ):
                        return False
                sources.add(extensions[_WEBP]["source"])
            # Application-defined extras have no glTF extension semantics.
            stack.extend(v for k, v in obj.items() if k != "extras")
    return bool(used) == bool(sources) and all(
        idx not in mismatches and _webp_envelope(asset, h["images"][idx])
        for idx in sources
    )


def verify_index_order(part, reopened):
    """Derive the exact legal subsequence independently of the writer.

    Use float64 determinants on stored local POSITIONs. A world transform
    can round a nonzero triangle to zero. Sort vertex IDs and encode parity
    to identify cyclic rotations without identifying opposite windings.
    """
    faces = part.faces
    positions = part.attrs["POSITION"]
    valid = np.empty(len(faces), dtype=bool)
    for start in range(0, len(faces), 65536):
        xyz = positions[faces[start : start + 65536]].astype(np.float64)
        x, y, z = (xyz[:, 1] - xyz[:, 0]).T
        u, v, w = (xyz[:, 2] - xyz[:, 0]).T
        valid[start : start + len(xyz)] = (
            (x * v != y * u) | (x * w != z * u) | (y * w != z * v)
        )
    nonzero = faces[valid]
    a, b, c = nonzero.T
    odd = (a > b) ^ (a > c) ^ (b > c)
    keys = np.sort(nonzero, axis=1)
    keys[odd, :2] = keys[odd, 1::-1]
    _, first = np.unique(keys.view("V12"), return_index=True)
    first.sort()
    if not np.array_equal(nonzero[first], reopened.faces):
        raise ValueError(
            "GLB readback violated the allowed index edits or source order"
        )
    return len(faces) - len(nonzero), len(nonzero) - len(first)


def regression(source, checked):
    """Residual incidence flags are allowed only when no count grows."""
    for view in ("indexed", "positions"):
        for key in ("boundary", "nonmanifold", "winding", "degenerate", "duplicates"):
            if checked[view][key] > source[view][key]:
                return f"worsened_{view}_{key}"
    return None
