"""Index cleanup copies have a different contract from closed-solid delivery."""

from base64 import b64decode, b64encode
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

from mesh_repair_advanced import glb
from mesh_repair_advanced.glb_io import encode, parse

if __package__:
    from .test_glb import fixture, POINTS, TETRA
else:
    from test_glb import fixture, POINTS, TETRA


WEBP = b64decode("UklGRiIAAABXRUJQVlA4IBYAAAAwAQCdASoBAAEADsD+JaQAA3AAAAAA")


def textured(*, fallback=False, uri=False):
    points = POINTS + [POINTS[0], [2, 0, 0]]
    faces = [[4, 2, 1], [0, 1, 5], *TETRA[1:]]
    h, b, view = fixture(
        points, faces, [[0, 0], [1, 0], [0, 1], [1, 1], [0.5, 0.5], [0, 0]]
    )
    h["extensionsUsed"] = ["EXT_texture_webp"]
    if not fallback:
        del h["textures"][0]["source"]
        h["extensionsRequired"] = ["EXT_texture_webp"]
    h["textures"][0]["extensions"] = {"EXT_texture_webp": {"source": 1}}
    if uri:
        image = {"uri": "data:image/webp;base64," + b64encode(WEBP).decode()}
    else:
        image = {"bufferView": view(WEBP), "mimeType": "image/webp"}
    h["images"].append(image)
    return h, b


class ReviewGLB(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.src = self.root / "source.glb"

    def run_case(self, h, b, **opts):
        raw = encode(h, bytes(b))
        self.src.write_bytes(raw)
        result = glb.run_glb(self.src, **opts)
        self.assertEqual(self.src.read_bytes(), raw)
        self.assertEqual(result, json.loads(Path(result["report_json"]).read_text()))
        if not result["candidate"]:
            self.assertFalse(
                Path(result["report_json"]).with_name("candidate.glb").exists()
            )
        return result

    def test_webp_split_seam_preserves_bytes_and_reports_remaining_flags(self):
        for fallback, uri in ((False, False), (True, True)):
            h, b = textured(fallback=fallback, uri=uri)
            audit = self.run_case(h, b)
            self.assertTrue(audit["review_eligible"])
            self.assertIsNone(audit["candidate"])
            for strict in (True, False):
                old = self.run_case(h, b, strict=strict, repair=True)
                self.assertEqual(old["withheld_reason"], "unsupported_repair_scope")
                self.assertIsNone(old["candidate"])
            r = self.run_case(h, b, review=True)
            self.assertTrue(r["repair_requested"])
            self.assertTrue(r["review"])
            self.assertEqual("index_cleanup_review", r["delivery_scope"])
            self.assertEqual("needs_review", r["delivery_status"])
            self.assertIsNone(r["verification"])
            self.assertIn("self_intersections", r["not_checked"])
            self.assertEqual(r["seams"]["uv_split"], 2)
            c = r["candidate"]
            self.assertTrue(c["review_required"])
            self.assertEqual(c["removed_zero_area"], 1)
            self.assertEqual(c["removed_duplicates"], 0)
            self.assertIn("open_boundary", c["residual_risks"])
            self.assertIn("boundary_reduction", c["residual_risks"])
            self.assertEqual(c["readback"]["indexed"]["boundary"], 4)
            self.assertEqual(c["readback"]["positions"]["boundary"], 0)
            self.assertTrue(c["readback"]["index_order_verified"])
            self.assertTrue(c["readback"]["topology_nonregression"])
            raw = Path(c["path"]).read_bytes()
            self.assertEqual(c["sha256"], sha256(raw).hexdigest())
            restored = parse(raw)
            self.assertEqual(restored.binary[: len(b)], bytes(b))
            for group in ("textures", "images", "materials", "nodes", "extensionsUsed"):
                self.assertEqual(restored.header[group], h[group])
            np.testing.assert_equal(restored.parts[0].faces, [[4, 2, 1], *TETRA[1:]])

    def test_reverse_winding_protected_and_first_occurrence_kept(self):
        faces = [[2, 1, 0], *TETRA, [0, 1, 2], [0, 0, 1]]
        h, b, _ = fixture(faces=faces)
        r = self.run_case(h, b, review=True, repair=True)
        c = r["candidate"]
        self.assertEqual((1, 1), (c["removed_zero_area"], c["removed_duplicates"]))
        self.assertIn("duplicates", c["residual_risks"])
        self.assertIn("nonmanifold", c["residual_risks"])
        self.assertEqual(r["delivery_status"], "needs_review")
        output = parse(Path(c["path"]).read_bytes())
        np.testing.assert_equal(
            output.parts[0].faces, [faces[0], *TETRA[1:], [0, 1, 2]]
        )

    def test_strict_is_mutually_exclusive_and_review_does_not_certify(self):
        h, b, _ = fixture(faces=TETRA + [TETRA[0]])
        for kwargs in (
            dict(review=True, strict=True),
            dict(review=1),
            dict(review="false"),
        ):
            with self.assertRaises(ValueError):
                self.run_case(h, b, **kwargs)
        r = self.run_case(h, b, review=True)
        self.assertEqual(r["delivery_status"], "needs_review")
        self.assertEqual(r["candidate"]["residual_risks"], [])
        strict = self.run_case(h, b, repair=True, strict=True)
        self.assertEqual(strict["delivery_status"], "ready")

    def test_no_edits_and_all_degenerate_leave_no_copy(self):
        for faces in (TETRA, TETRA + [[0, 1, 2]], [[0, 0, 1]], TETRA[:1]):
            h, b, _ = fixture(faces=faces)
            r = self.run_case(h, b, review=True)
            self.assertIsNone(r["candidate"])
            self.assertIn(
                r["withheld_reason"], ("no_index_defect", "no_safe_index_cleanup")
            )
            self.assertNotEqual(r["delivery_status"], "ready")

    def test_malformed_or_nontexture_extension_withheld(self):
        cases = (
            lambda h: h.update(extensionsUsed=[]),
            lambda h: h.update(
                extensionsUsed=["KHR_materials_unlit", "EXT_texture_webp"]
            ),
            lambda h: h["nodes"][0].update(
                extensions={"EXT_texture_webp": {"source": 1}}
            ),
            lambda h: h["textures"][0]["extensions"]["EXT_texture_webp"].update(
                source=0
            ),
            lambda h: h["images"][1].update(mimeType="image/png"),
            lambda h: h["accessors"][3].update(extensions={"EXAMPLE": {}}),
            lambda h: h["materials"][0].update(alphaMode="BLEND"),
            lambda h: h["nodes"][0].update(scale=[-1, 1, 1]),
        )
        for change in cases:
            h, b = textured()
            change(h)
            self.assertFalse(self.run_case(h, b)["review_eligible"])
            self.assertIsNone(self.run_case(h, b, review=True)["candidate"])

    def test_webp_envelope_and_fallback_checked(self):
        h, b = textured(fallback=True)
        h["textures"][0]["source"] = 1
        self.assertIsNone(self.run_case(h, b, review=True)["candidate"])
        h, b = textured()
        view = h["bufferViews"][h["images"][1]["bufferView"]]
        # Some exporters include two bytes of space padding in the image view.
        start = view["byteOffset"]
        view["byteLength"] += 2
        b[-2:] = b"  "
        self.assertIsNotNone(self.run_case(h, b, review=True)["candidate"])
        b[start + 4 : start + 8] = (999999).to_bytes(4, "little")
        self.assertIsNone(self.run_case(h, b, review=True)["candidate"])

    def test_truncated_webp_header_does_not_qualify(self):
        for size in (1, 3, 9):
            h, b = textured(uri=True)
            raw = (b"RIFF" + (12 + size).to_bytes(4, "little") + b"WEBPVP8 "
                   + size.to_bytes(4, "little") + bytes(size))
            h["images"][1]["uri"] = "data:image/webp;base64," + b64encode(raw).decode()
            self.assertIsNone(self.run_case(h, b, review=True)["candidate"])

    def test_user_extras_with_extension_key_preserved(self):
        h, b = textured()
        h["extras"] = {"extensions": ["custom", "metadata"]}
        c = self.run_case(h, b, review=True)["candidate"]
        self.assertEqual(parse(Path(c["path"]).read_bytes()).header["extras"], h["extras"])

    def test_non_webp_image_warning_kept_on_review_copy(self):
        h, b, _ = fixture(faces=TETRA + [[0, 1, 1]])
        h["images"][0]["mimeType"] = "image/jpeg"
        r = self.run_case(h, b, review=True)
        self.assertIn("image_mime_mismatch", r["candidate"]["residual_risks"])
        self.assertEqual(r["delivery_status"], "needs_review")

    def test_opposite_winding_and_world_only_zeros_do_not_prompt_cleanup(self):
        for awkward in (False, True):
            points = POINTS + [[2, 1e-25, 0]]
            h, b, _ = fixture(points, TETRA + [[0, 1, 4] if awkward else [0, 1, 2]])
            if awkward:
                h["nodes"][0]["translation"] = [1e10, 1e10, 1e10]
            self.assertFalse(self.run_case(h, b)["review_eligible"])

    def test_no_new_boundary_even_on_an_already_open_surface(self):
        h, b, _ = fixture(faces=[*TETRA[:2], TETRA[0]])
        r = self.run_case(h, b, review=True)
        self.assertIsNone(r["candidate"])
        self.assertEqual(r["delivery_status"], "failed")
        self.assertEqual(r["withheld_reason"], "worsened_indexed_boundary")

    def test_only_exactly_zero_local_area_removed(self):
        points = POINTS + [[2, 0, 0], [2, 1e-25, 0]]
        h, b, _ = fixture(points, TETRA + [[0, 1, 4], [0, 1, 5]])
        h["nodes"][0].update(translation=[1e10, 1e10, 1e10])
        r = self.run_case(h, b, review=True)
        c = r["candidate"]
        self.assertEqual(c["removed_zero_area"], 1)
        self.assertNotIn("oriented_triangle_set_equal", c["readback"])
        self.assertTrue(c["readback"]["index_order_verified"])
        output = parse(Path(c["path"]).read_bytes())
        np.testing.assert_equal(output.parts[0].faces, TETRA + [[0, 1, 5]])

    def test_readback_tracks_exact_defect_sets_in_each_view(self):
        h, b, _ = fixture(faces=TETRA + [TETRA[0]])
        r = self.run_case(h, b, review=True)
        self.assertTrue(r["candidate"]["readback"]["topology_nonregression"])
        for delta in r["vertex_changes"]["copy"].values():
            self.assertEqual(3, delta["resolved_defects"])
            self.assertEqual(0, delta["introduced_defects"])
            self.assertEqual(0, delta["persistent_defects"])
            self.assertEqual("complete", delta["verification_coverage"])

    def test_lower_count_cannot_hide_new_location_on_reopened_copy(self):
        # Fault injection simulates a regressing readback in just one view.
        # All legacy count gates pass. Only a full ID comparison catches it.
        h, b, _ = fixture(faces=TETRA + [TETRA[0]])
        old = np.array([0, 1, 2])
        empty = np.array([], dtype=int)
        new = np.array([3])
        for view, after in (("indexed", [new, empty]), ("positions", [empty, new])):
            with patch("mesh_repair_advanced.glb_audit._vertex_defects",
                       side_effect=[old, old, *after]):
                r = self.run_case(h, b, review=True)
            self.assertIsNone(r["candidate"])
            self.assertEqual(f"introduced_{view}_nonmanifold_vertices", r["withheld_reason"])
            delta = r["vertex_changes"]["copy"][view]
            self.assertEqual(3, delta["resolved_defects"])
            self.assertEqual([3], delta["examples"]["introduced"])
            self.assertNotEqual("ready", r["delivery_status"])

    def test_candidate_rejects_payload_corruption_and_reordering(self):
        h, b = textured()
        old_patch = glb._patch

        def corrupt(asset, kept):
            data = bytearray(old_patch(asset, kept))
            data[data.index(WEBP) + 15] ^= 1
            return bytes(data)

        for failure in (
            patch.object(glb, "_patch", corrupt),
            patch.object(
                glb,
                "_retained",
                return_value=np.array([[4, 2, 1], *TETRA[1:]][::-1], dtype=np.int32),
            ),
        ):
            with failure, self.assertRaisesRegex(ValueError, "readback"):
                self.run_case(h, b, review=True)
            self.assertFalse(list(self.root.rglob("candidate.glb")))
