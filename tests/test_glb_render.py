"""Render copies retain the original mesh and expose an optional manifold index view."""

from base64 import b64encode
from copy import deepcopy
from io import BytesIO
import json
import sys
import unittest
from unittest.mock import patch

import numpy as np

from mesh_repair_advanced import glb_render
from mesh_repair_advanced.glb_audit import _manifold
from mesh_repair_advanced.glb_io import encode, parse

if __package__:
    from .test_glb import POINTS, TETRA, PNG, fixture
    from .test_glb_review import WEBP
else:
    from test_glb import POINTS, TETRA, PNG, fixture
    from test_glb_review import WEBP


EXT = "EXT_mesh_manifold"
MAPPED = np.array(TETRA, dtype=np.int32)


def _seam():
    return fixture(
        POINTS + [POINTS[0]], [[4, 2, 1], *TETRA[1:]],
        [[0, 0], [1, 0], [0, 1], [1, 1], [0.5, 0.5]],
    )


def _write(header, binary, mapped=MAPPED, **kwargs):
    raw = encode(header, bytes(binary))
    return glb_render.render_payload(parse(raw), raw, mapped, **kwargs)


def _pillow():
    try:
        from PIL import Image, __version__
    except ImportError:
        raise unittest.SkipTest("Requires optional Pillow >= 11.2")
    if tuple(int(v) for v in __version__.split(".")[:2]) < (11, 2):
        raise unittest.SkipTest("Requires optional Pillow >= 11.2")
    return Image


class RenderPayloadTests(unittest.TestCase):
    def test_sparse_accessors_share_views_and_preserve_render_data(self):
        for code, dtype in [(5121, "u1"), (5123, "<u2"), (5125, "<u4")]:
            with self.subTest(code=code):
                h, b, view = _seam()
                faces = np.asarray([[4, 2, 1], *TETRA[1:]], dtype=dtype)
                offset = 4
                h["accessors"][3].update(
                    componentType=code, byteOffset=offset,
                    bufferView=view(bytes(offset) + faces.tobytes(), target=34963),
                )
                raw = encode(h, bytes(b))
                source = parse(raw)
                payload, evidence = glb_render.render_payload(source, raw, MAPPED)
                json.dumps(evidence, allow_nan=False)
                self.assertEqual(source.header, h)
                self.assertEqual(evidence["merged_corners"], 1)
                self.assertTrue(evidence["manifold_extension"])
                for field in ("texture_bytes_equal", "attributes_equal", "render_indices_equal"):
                    self.assertTrue(evidence[field])
                copy = parse(payload)
                self.assertEqual(bytes(copy.binary[:len(b)]), bytes(b))
                np.testing.assert_array_equal(copy.parts[0].faces, faces)
                self.assertEqual(copy.header["materials"], h["materials"])
                self.assertEqual(copy.header["extensionsUsed"], [EXT])
                self.assertNotIn("extensionsRequired", copy.header)
                ext = copy.header["meshes"][0]["extensions"][EXT]
                target = ext["manifoldPrimitive"]
                self.assertEqual(target["attributes"], {"POSITION": 0})
                self.assertNotIn("material", target)
                self.assertNotIn("targets", target)
                acc = copy.header["accessors"][target["indices"]]
                self.assertEqual(acc["componentType"], code)
                self.assertEqual(acc["bufferView"], h["accessors"][3]["bufferView"])
                self.assertEqual(acc["byteOffset"], offset)
                sparse = acc["sparse"]
                for name, key in (("mergeIndices", "indices"), ("mergeValues", "values")):
                    merge = copy.header["accessors"][ext[name]]
                    self.assertEqual(merge["bufferView"], sparse[key]["bufferView"])
                    self.assertEqual(merge["count"], sparse["count"])
                    self.assertNotIn("target", copy.header["bufferViews"][merge["bufferView"]])
                self.assertEqual(_manifold(copy)[0]["merged_corners"], 1)
                np.testing.assert_array_equal(
                    copy.accessor(target["indices"], indices=True, sparse=True), MAPPED.ravel()
                )

    def test_manifold_without_changes_reuses_original_indices(self):
        h, b, _ = fixture()
        payload, result = _write(h, b)
        self.assertEqual(result["merged_corners"], 0)
        copy = parse(payload)
        ext = copy.header["meshes"][0]["extensions"][EXT]
        self.assertEqual(set(ext), {"manifoldPrimitive"})
        self.assertEqual(ext["manifoldPrimitive"]["indices"], 3)
        self.assertEqual(copy.binary, b)

    def test_invalid_or_inconsistent_seam_is_rejected(self):
        h, b, _ = _seam()
        changed = MAPPED.copy()
        changed[0, 0] = 1
        split = MAPPED.copy()
        split[1, 0] = 4
        for bad in [MAPPED[:-1], MAPPED.astype(float), MAPPED - 1, MAPPED + 9, changed, split]:
            with self.subTest(faces=str(bad)), self.assertRaises(ValueError):
                _write(h, b, bad)
        with self.assertRaisesRegex(ValueError, "topology"):
            _write(h, b, parse(encode(h, bytes(b))).parts[0].faces)
        h["materials"][0]["alphaMode"] = "BLEND"
        with self.assertRaisesRegex(ValueError, "alpha_material"):
            _write(h, b)

    def test_independent_source_and_readback_enforced(self):
        h, b, _ = _seam()
        raw = encode(h, bytes(b))
        edited = parse(raw)
        edited.header["materials"][0]["name"] = "edited"
        with self.assertRaisesRegex(ValueError, "differs"):
            glb_render.render_payload(edited, raw, MAPPED)

        def corrupt(header, binary):
            changed = deepcopy(header)
            changed["materials"][0]["name"] = "lost"
            return encode(changed, binary)

        with patch.object(glb_render, "encode", corrupt):
            with self.assertRaisesRegex(ValueError, "readback"):
                _write(h, b)

    def test_webp_preserved_without_decoder(self):
        h, b, view = _seam()
        h["extensionsUsed"] = ["EXT_texture_webp"]
        h["extensionsRequired"] = ["EXT_texture_webp"]
        h["images"] = [dict(bufferView=view(WEBP), mimeType="image/webp")]
        h["textures"] = [{"extensions": {"EXT_texture_webp": {"source": 0}}}]
        with patch.dict(sys.modules, {"PIL": None}):
            payload, result = _write(h, b, fix_image_types=True)
        copy = parse(payload)
        self.assertEqual(copy.header["extensionsRequired"], ["EXT_texture_webp"])
        self.assertEqual(copy.header["extensionsUsed"], ["EXT_texture_webp", EXT])
        self.assertEqual(copy.header["images"], h["images"])
        self.assertEqual(result["image_types_fixed"], 0)

    def test_no_decoder_by_default_and_missing_dependency_fails_closed(self):
        h, b, _ = _seam()
        h["images"][0]["mimeType"] = "image/jpeg"
        with patch.dict(sys.modules, {"PIL": None}):
            payload, result = _write(h, b)
            self.assertEqual(parse(payload).header["images"], h["images"])
            self.assertEqual(result["image_mime_mismatches"], 1)
            with self.assertRaisesRegex(ValueError, "Pillow"):
                _write(h, b, fix_image_types=True)
            with self.assertRaises(ValueError):
                _write(h, b, None)

    def test_embedded_png_and_jpeg_data_uri_corrected_without_editing_bytes(self):
        image = _pillow()
        jpeg = BytesIO()
        image.new("RGB", (2, 2), "blue").save(jpeg, "JPEG")
        text = b64encode(jpeg.getvalue()).decode("ascii")
        h, b, _ = _seam()
        h["images"][0]["mimeType"] = "image/jpeg"
        h["images"].append(dict(uri="data:image/png;base64," + text, mimeType="image/png"))
        for mapped in (None, MAPPED):
            payload, result = _write(h, b, mapped, fix_image_types=True)
            copy = parse(payload)
            self.assertFalse(copy.image_mismatches)
            self.assertEqual(result["image_types_fixed"], 2)
            self.assertEqual(result["manifold_extension"], mapped is not None)
            self.assertEqual(copy.header["images"][0]["mimeType"], "image/png")
            self.assertEqual(copy.header["images"][1]["uri"], "data:image/jpeg;base64," + text)
            self.assertEqual(copy.header["images"][1]["mimeType"], "image/jpeg")
            if mapped is None:
                self.assertEqual(copy.header["meshes"], h["meshes"])
                self.assertEqual(copy.binary, b)

    def test_invalid_or_over_budget_images_do_not_grant_corrections(self):
        _pillow()
        h, b, view = _seam()
        h["images"][0]["mimeType"] = "image/jpeg"
        with patch.object(glb_render, "_MAX_PIXELS", 0):
            with self.assertRaisesRegex(ValueError, "pixel budget"):
                _write(h, b, fix_image_types=True)
        with patch.object(glb_render, "_MAX_IMAGE_BYTES", 1):
            with self.assertRaisesRegex(ValueError, "byte budget"):
                _write(h, b, fix_image_types=True)
        for raw in (PNG[:18], PNG[:-15], WEBP):
            h["images"][0]["bufferView"] = view(raw)
            with self.assertRaises(ValueError):
                _write(h, b, fix_image_types=True)
