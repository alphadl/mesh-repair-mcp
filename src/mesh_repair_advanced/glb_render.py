"""Create a render-preserving GLB with an optional, independently readable solid index view."""

from base64 import b64decode
from copy import deepcopy
from io import BytesIO
import struct
import warnings

import numpy as np

from .glb_audit import _MAX_LINK_FACES, _manifold
from .glb_io import MAX_BYTES, encode, parse

_EXTENSION = "EXT_mesh_manifold"
_FORMATS = {"image/jpeg": "JPEG", "image/png": "PNG"}
_MAX_PIXELS = 32 * 1024**2
_MAX_IMAGE_BYTES = 64 * 1024**2


def _image_bytes(asset, image):
    if "uri" in image:
        return b64decode(image["uri"].partition(",")[2], validate=True)
    view = asset.header["bufferViews"][image["bufferView"]]
    start = view.get("byteOffset", 0)
    return asset.binary[start : start + view["byteLength"]]


def _decode(raw, mime, remaining):
    try:
        from PIL import Image, ImageFile, __version__
        version = tuple(int(x) for x in __version__.split(".")[:2])
    except (ImportError, ValueError) as exc:
        raise ValueError("Image type correction requires Pillow >= 11.2") from exc
    if version < (11, 2) or ImageFile.LOAD_TRUNCATED_IMAGES:
        raise ValueError("Image type correction requires Pillow >= 11.2 with strict decoding")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with BytesIO(raw) as stream:
                fmt = _FORMATS[mime]
                with Image.open(stream, formats=[fmt]) as image:
                    pixels = image.width * image.height
                    if pixels > remaining:
                        raise ValueError("Image pixel budget exceeded")
                    if image.format != fmt or getattr(image, "n_frames", 1) != 1:
                        raise ValueError("Only static PNG and JPEG images can be corrected")
                    image.verify()
                # verify() does not decompress the pixel data. Reopen separately.
                stream.seek(0)
                with Image.open(stream, formats=[fmt]) as image:
                    image.load()
        return pixels
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("Embedded image failed full PNG/JPEG decoding") from exc


def _fix_types(asset, header):
    remaining, budget = _MAX_PIXELS, _MAX_IMAGE_BYTES
    mismatches = asset.image_mismatches
    if len(mismatches) > 64:
        raise ValueError("Too many image declarations to correct")
    for row in mismatches:
        image = header["images"][row["image"]]
        mime = row["signature"]
        declared = image.get("mimeType", mime)
        if (mime not in _FORMATS or row["declared"] not in _FORMATS
                or not isinstance(declared, str) or declared not in _FORMATS):
            raise ValueError("Only JPEG/PNG image declaration mismatches can be corrected")
        raw = _image_bytes(asset, image)
        budget -= len(raw)
        if budget < 0:
            raise ValueError("Image byte budget exceeded")
        remaining -= _decode(raw, mime, remaining)
        if "uri" in image:
            image["uri"] = f"data:{mime};base64," + image["uri"].partition(",")[2]
        if "mimeType" in image or "bufferView" in image:
            image["mimeType"] = mime
    return len(mismatches)


def _edits(part, mapped):
    faces = part.faces
    if len(faces) > _MAX_LINK_FACES:
        raise ValueError("Manifold mapping exceeds vertex link verification budget")
    if (not isinstance(mapped, np.ndarray) or mapped.shape != faces.shape
            or mapped.dtype.kind not in "iu" or mapped.min() < 0
            or mapped.max() >= len(part.vertices)):
        raise ValueError("Expected mapped face indices in original POSITION numbering")
    original = faces.ravel()
    target = mapped.ravel()
    # A render vertex may have only one representative, and that representative
    # must itself be an unchanged, used vertex. Reject splits, chains and cycles.
    representatives = np.full(len(part.vertices), -1, dtype=np.int32)
    representatives[original] = target
    if (not np.array_equal(representatives[original], target)
            or not np.array_equal(representatives[target], target)):
        raise ValueError("Inconsistent seam representatives")
    merged = np.flatnonzero(
        (representatives >= 0) & (representatives != np.arange(len(representatives), dtype=np.int32))
    )
    local = part.attrs["POSITION"]
    if not np.array_equal(local[merged], local[representatives[merged]]):
        raise ValueError("Seam mapping changes local POSITION values")
    return np.flatnonzero(original != target)


def _append_mapping(header, binary, mapped, edits):
    mesh = header["meshes"][0]
    primitive = mesh["primitives"][0]
    indices = primitive["indices"]
    base = header["accessors"][indices]
    position = primitive["attributes"]["POSITION"]
    target = {"attributes": {"POSITION": position}, "indices": indices, "mode": 4}
    ext = {"manifoldPrimitive": target}
    mesh["extensions"] = {_EXTENSION: ext}
    header.setdefault("extensionsUsed", []).append(_EXTENSION)
    if not len(edits):
        return

    def append(values, code):
        dtype = {5121: "u1", 5123: "<u2", 5125: "<u4"}[code]
        size = len(values) * np.dtype(dtype).itemsize
        if len(binary) + size > MAX_BYTES:
            raise ValueError("Manifold mapping exceeds GLB byte budget")
        binary.extend(bytes(-len(binary) % 4))
        view = len(header["bufferViews"])
        header["bufferViews"].append(dict(buffer=0, byteOffset=len(binary), byteLength=size))
        binary.extend(values.astype(dtype, copy=False).tobytes())
        header["accessors"].append(dict(
            bufferView=view, count=len(values), type="SCALAR", componentType=code,
        ))
        return len(header["accessors"]) - 1, view

    # Both the sparse overlay and the explicit merge accessors use the same
    # two tightly packed views. The backing render accessor stays untouched.
    code = base["componentType"]
    ext["mergeIndices"], ids = append(edits, 5125)
    ext["mergeValues"], values = append(mapped.ravel()[edits], code)
    target["indices"] = len(header["accessors"])
    header["accessors"].append(dict(
        bufferView=base["bufferView"], byteOffset=base.get("byteOffset", 0),
        componentType=code, count=base["count"], type="SCALAR",
        min=[int(mapped.min())], max=[int(mapped.max())],
        sparse=dict(
            count=len(edits), indices=dict(bufferView=ids, componentType=5125),
            values=dict(bufferView=values),
        ),
    ))
    header["buffers"][0]["byteLength"] = len(binary)


def _render_equal(before, after):
    a, b = before.parts[0], after.parts[0]
    return (
        np.array_equal(a.faces, b.faces)
        and a.attrs.keys() == b.attrs.keys()
        and all(np.array_equal(values, b.attrs[k]) for k, values in a.attrs.items())
        and np.array_equal(a.vertices, b.vertices)
        and np.array_equal(a.transform, b.transform)
    )


def render_payload(asset, source_bytes, mapped_faces, *, fix_image_types=False):
    """Return a verified copy. Geometric intersection approval belongs to the caller."""
    from .glb import _pinched_vertices, _scope_blocker

    if type(fix_image_types) is not bool:
        raise ValueError("fix_image_types must be boolean")
    original = parse(source_bytes)
    blocker = _scope_blocker(original, True)
    if blocker:
        raise ValueError(f"Cannot write GLB in this scope: {blocker}")
    if (asset.header != original.header or asset.binary != original.binary
            or len(asset.parts) != 1 or not _render_equal(asset, original)):
        raise ValueError("GLB asset differs from provided source bytes")
    header = deepcopy(original.header)
    fixed = _fix_types(original, header) if fix_image_types else 0
    # Include original padding bytes verbatim before aligned appended views.
    start = 28 + struct.unpack_from("<I", source_bytes, 12)[0]
    binary = bytearray(memoryview(source_bytes)[start:])
    count = 0
    if mapped_faces is not None:
        edits = _edits(original.parts[0], mapped_faces)
        count = len(edits)
        _append_mapping(header, binary, mapped_faces, edits)
    elif not fixed:
        raise ValueError("No approved mapping or image type correction to write")
    payload = encode(deepcopy(header), bytes(binary))
    restored = parse(payload)
    if (restored.header != header or restored.binary[:len(original.binary)] != original.binary
            or restored.header.get("materials") != original.header.get("materials")
            or not _render_equal(original, restored)
            or restored.image_mismatches != ([] if fixed else original.image_mismatches)):
        raise ValueError("GLB readback changed render geometry, metadata or binary payload")
    for a, b in zip(original.header.get("images", []), restored.header.get("images", []), strict=True):
        if (a.get("bufferView") != b.get("bufferView")
                or a.get("uri", "").partition(",")[2] != b.get("uri", "").partition(",")[2]):
            raise ValueError("GLB readback changed a texture payload")
    if mapped_faces is not None:
        reports = _manifold(restored)
        ext = restored.header["meshes"][0]["extensions"][_EXTENSION]
        idx = ext["manifoldPrimitive"]["indices"]
        actual = restored.accessor(idx, indices=True, sparse=True)
        if (len(reports) != 1 or reports[0]["merged_corners"] != count
                or not np.array_equal(actual, mapped_faces.ravel())
                or _pinched_vertices(actual.reshape(-1, 3).astype(np.int32), len(original.parts[0].vertices))):
            raise ValueError("GLB readback failed manifold or vertex link verification")
    return payload, dict(
        image_types_fixed=fixed, merged_corners=count, texture_bytes_equal=True,
        attributes_equal=True, render_indices_equal=True, materials_equal=True,
        manifold_extension=mapped_faces is not None,
        image_mime_mismatches=len(restored.image_mismatches),
    )
