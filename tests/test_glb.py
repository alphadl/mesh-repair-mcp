"""GLB inspection, seam evidence, explicit mappings and saved-copy checks."""

from base64 import b64encode
from contextlib import redirect_stdout
from copy import deepcopy
import io
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

from mesh_repair_advanced.glb import main, run_glb
from mesh_repair_advanced.glb_io import encode, parse


TETRA = [[0, 2, 1], [0, 1, 3], [0, 3, 2], [1, 2, 3]]
POINTS = [[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]]
# One embedded PNG with a single pixel. No decoder required.
PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010804000000b51c0c020000000b4944415478da6364f80f00010501012718e3660000000049454e44ae426082"
)


def fixture(points=POINTS, faces=TETRA, uv=None):
    h = dict(
        asset={"version": "2.0"},
        scene=0,
        scenes=[{"nodes": [0]}],
        nodes=[{"mesh": 0}],
        buffers=[{}],
        bufferViews=[],
        accessors=[],
        images=[],
        textures=[{"source": 0}],
        materials=[{"pbrMetallicRoughness": {"baseColorTexture": {"index": 0}}}],
    )
    buf = bytearray()

    def view(payload, **kw):
        pos = len(buf)
        buf.extend(payload)
        buf.extend(bytes(-len(buf) % 4))
        h["bufferViews"].append(
            dict(buffer=0, byteOffset=pos, byteLength=len(payload), **kw)
        )
        h["buffers"][0]["byteLength"] = len(buf)
        return len(h["bufferViews"]) - 1

    # Interleave position, UV, normal data.
    if uv is None:
        uv = np.asarray(points)[:, :2]
    normals = np.tile([0, 0, 1], (len(points), 1))
    if len(points) > 4:
        normals[-1] = [0, 1, 0]
    layout = np.column_stack([points, uv, normals]).astype("<f4")
    geometry = view(layout.tobytes(), byteStride=32)
    for offset, kind in ((0, "VEC3"), (12, "VEC2"), (20, "VEC3")):
        h["accessors"].append(
            dict(
                bufferView=geometry,
                componentType=5126,
                type=kind,
                count=len(points),
                byteOffset=offset,
            )
        )
    h["accessors"][0].update(
        min=np.min(points, axis=0).tolist(), max=np.max(points, axis=0).tolist()
    )
    ix = np.asarray(faces, "<u2")
    h["accessors"].append(
        dict(
            bufferView=view(ix.tobytes()),
            componentType=5123,
            type="SCALAR",
            count=ix.size,
        )
    )
    h["images"].append(dict(bufferView=view(PNG), mimeType="image/png"))
    prim = {
        "indices": 3,
        "attributes": {"POSITION": 0, "TEXCOORD_0": 1, "NORMAL": 2},
        "material": 0,
    }
    h["meshes"] = [{"primitives": [prim]}]
    return h, buf, view


class TestGLB(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.src = self.root / "part.glb"
        self.out = self.root / "review"

    def run_case(self, h, buf, **options):
        raw = encode(h, bytes(buf))
        self.src.write_bytes(raw)
        result = run_glb(self.src, self.out, **options)
        self.assertEqual(raw, self.src.read_bytes())
        self.assertEqual(
            result, json.loads(Path(result["report_json"]).read_text(encoding="utf-8"))
        )
        return result

    def test_intact(self):
        h, b, _ = fixture()
        r = self.run_case(h, b, repair=True)
        self.assertEqual("pass", r["status"])
        self.assertEqual("needs_review", r["delivery_status"])
        self.assertIsNone(r["verification"])
        self.assertIsNone(r["candidate"])
        self.assertEqual(r["indexed"], r["positions"])
        self.assertIn("self_intersections", r["not_checked"])
        self.assertEqual(1, r["attributes"]["images"])
        with self.assertRaises(ValueError):
            run_glb(self.src, self.out)

    def test_strict_compares_instances_in_world_space(self):
        h, b, _ = fixture()
        h["scenes"][0]["nodes"].append(1)
        h["nodes"].append({"mesh": 0, "translation": [0.16, 0.22, 0.13]})
        r = self.run_case(h, b, strict=True, lang="zh")
        self.assertEqual(("pass", "failed"), (r["status"], r["delivery_status"]))
        self.assertEqual(r["source_sha256"], r["verification"]["sha256"])
        checks = r["verification"]["self_intersections"]
        self.assertGreater(checks["violation_count_at_least"], 0)
        self.assertEqual("fail", checks["status"])
        self.assertIn("自交检查", Path(r["report_html"]).read_text(encoding="utf-8"))
        with redirect_stdout(io.StringIO()):
            self.assertEqual(0, main([str(self.src)]))
            self.assertEqual(1, main([str(self.src), "--strict"]))

        h["nodes"][1]["translation"] = [2, 0, 0]
        self.out = self.root / "separate"
        r = self.run_case(h, b, strict=True)
        self.assertEqual("ready", r["delivery_status"])
        self.assertEqual("source", r["verification"]["target"])
        self.assertEqual("complete_float", r["verification"]["self_intersections"]["coverage"])
        self.assertNotIn("self_intersections", r["not_checked"])
        self.assertIn("printability", r["not_checked"])
        with redirect_stdout(io.StringIO()):
            self.assertEqual(0, main([str(self.src), "--strict", "--json"]))

    def test_strict_checks_reopened_copy_before_publication(self):
        faces = np.vstack([TETRA, np.asarray(TETRA) + 4, TETRA[:1]])
        for delta, expected in [([0.16, 0.22, 0.13], "failed"), ([2, 0, 0], "ready")]:
            points = np.vstack([POINTS, np.asarray(POINTS) + delta])
            h, b, _ = fixture(points, faces)
            self.out = self.root / expected
            r = self.run_case(h, b, strict=True, repair=True)
            self.assertEqual("failed", r["source_status"])
            self.assertEqual(expected, r["delivery_status"])
            self.assertEqual("candidate", r["verification"]["target"])
            self.assertNotEqual(r["source_sha256"], r["verification"]["sha256"])
            if expected == "ready":
                self.assertEqual("repaired", r["status"])
                self.assertTrue(r["candidate"]["review_required"])
                self.assertEqual(r["candidate"]["sha256"], r["verification"]["sha256"])
            else:
                self.assertEqual("strict_failed", r["withheld_reason"])
                self.assertIsNone(r["candidate"])
                self.assertFalse((self.out / "candidate.glb").exists())

    def test_strict_blocks_partial_search_and_skipped_checks(self):
        from mesh_repair_advanced.verification import triangle_intersections

        h, b, _ = fixture(faces=TETRA + TETRA[:1])
        with patch(
            "mesh_repair_advanced.glb.triangle_intersections",
            side_effect=lambda *a, **kw: triangle_intersections(*a, max_tests=1, **kw),
        ):
            r = self.run_case(h, b, strict=True, repair=True)
        checks = r["verification"]["self_intersections"]
        self.assertTrue(checks["budget_exhausted"])
        self.assertEqual("unknown", checks["status"])
        self.assertEqual("needs_review", r["delivery_status"])
        self.assertFalse((self.out / "candidate.glb").exists())

        h, b, _ = fixture(faces=TETRA[:1])
        self.out = self.root / "open"
        r = self.run_case(h, b, strict=True)
        self.assertEqual("needs_review", r["delivery_status"])
        self.assertIsNone(r["verification"])
        self.assertIn("vertex_links", r["not_checked"])

    def test_strict_rejects_two_closed_rings_at_one_vertex(self):
        points = POINTS + [[-1, 0, 0], [0, -1, 0], [0, 0, -1]]
        faces = TETRA + np.array([0, 4, 6, 5])[TETRA].tolist()
        h, b, _ = fixture(points, faces)
        r = self.run_case(h, b, strict=True)
        self.assertEqual(("pass", "failed"), (r["status"], r["delivery_status"]))
        self.assertEqual(1, r["verification"]["vertex_links"]["non_manifold_vertices"])

    def test_cleanup_preserves_source_and_appearance_data(self):
        h, b, _ = fixture(faces=TETRA + [[2, 1, 0], [0, 1, 1]])
        r = self.run_case(h, b, repair=True)
        self.assertEqual(("repaired", "failed"), (r["status"], r["source_status"]))
        self.assertEqual("needs_review", r["delivery_status"])
        c = r["candidate"]
        self.assertTrue(c["review_required"])
        self.assertEqual(c["removed_faces"], 2)
        restored = parse(Path(c["path"]).read_bytes())
        self.assertEqual(restored.binary[: len(b)], bytes(b))
        np.testing.assert_equal(restored.parts[0].faces, TETRA)
        self.assertEqual(h["materials"], restored.header["materials"])
        self.assertEqual(c["readback"]["indexed"]["nonmanifold"], 0)
        self.assertEqual(run_glb(c["path"])["status"], "pass")

    def test_data_uri_preservation_and_texture_extension_references(self):
        h, b, _ = fixture(faces=TETRA + [TETRA[0]])
        h["images"] = [dict(uri="data:image/png;base64," + b64encode(PNG).decode())]
        result = self.run_case(h, b, repair=True)
        restored = parse(Path(result["candidate"]["path"]).read_bytes())
        self.assertEqual(h["images"], restored.header["images"])
        self.out = self.root / "extension"
        h["extensionsUsed"] = h["extensionsRequired"] = ["EXT_texture_webp"]
        h["textures"] = [{"extensions": {"EXT_texture_webp": {"source": 0}}}]
        # No image decode. Only the reference is checked.
        self.assertIsNone(self.run_case(h, b, repair=True)["candidate"])
        h["images"][0]["uri"] = "data:image/png;base64,AA!@"
        with self.assertRaises(ValueError):
            self.run_case(h, b)
        h["extensionsRequired"] = ["UNSUPPORTED_extension"]
        with self.assertRaisesRegex(ValueError, "UNSUPPORTED_extension"):
            self.run_case(h, b)

    def test_image_signature_warning_is_separate_from_topology(self):
        h, b, _ = fixture()
        h["images"] = [dict(uri="data:image/png;base64,/9j/4AAQ")]
        r = self.run_case(h, b)
        self.assertEqual(r["status"], "pass")
        self.assertEqual(r["attributes"]["image_mime_mismatches"], 1)
        self.assertEqual(
            r["attributes"]["image_mime_examples"][0]["signature"], "image/jpeg"
        )
        self.assertIn("file signature disagree", Path(r["report_html"]).read_text())
        self.out = self.root / "strict"
        self.assertEqual("needs_review", self.run_case(h, b, strict=True)["delivery_status"])

    def test_read_only_and_refused_repairs(self):
        for face, attr, repair in [
            ([0, 2, 1], {}, False),
            ([0, 1, 2], {}, True),
            ([0, 2, 1], {"alphaMode": "BLEND"}, True),
            ([0, 1, 1], {"alphaMode": "MASK"}, True),
        ]:
            h, b, _ = fixture(faces=TETRA + [face])
            h["materials"][0].update(attr)
            self.out = self.out.with_name(self.out.name + "x")
            r = self.run_case(h, b, repair=repair)
            self.assertEqual("failed", r["status"])
            self.assertIsNone(r["candidate"])
            self.assertFalse((self.out / "candidate.glb").exists())

    def test_does_not_fill_or_weld_uv_split(self):
        h, b, _ = fixture(
            POINTS + [POINTS[0]],
            [[4, 2, 1], *TETRA[1:]],
            uv=[[0, 0], [1, 0], [0, 1], [1, 1], [0.5, 0.5]],
        )
        r = self.run_case(h, b, repair=True, lang="zh")
        self.assertEqual("needs_review", r["status"])
        self.assertEqual(r["indexed"]["boundary"], 4)
        self.assertEqual(r["positions"]["boundary"], 0)
        self.assertEqual(r["seams"]["uv_split"], 2)
        self.assertEqual(r["seams"]["normal_split"], 2)
        self.assertIsNone(r["candidate"])
        self.assertIn("边界", Path(r["report_html"]).read_text(encoding="utf-8"))

    def test_touching_parts_and_transform(self):
        h, b, _ = fixture()
        h["nodes"] = [
            {"children": [1, 2], "translation": [1, 0, 1]},
            {"mesh": 0},
            {"mesh": 0, "translation": [0, 0, 0]},
        ]
        r = self.run_case(h, b, repair=True)
        self.assertEqual(8, r["indexed"]["vertices"])
        self.assertEqual(4, r["positions"]["vertices"])
        self.assertEqual(6, r["positions"]["nonmanifold"])
        self.assertIn("grouped_nonmanifold", r["risks"])
        self.assertIsNone(r["candidate"])
        self.assertEqual([1.0, 0.0, 1.0], r["regions"]["grouped_nonmanifold_xyz"][0][0])
        h["nodes"][2]["translation"] = [2, 0, 0]
        self.out = self.root / "separate"
        self.assertEqual(self.run_case(h, b)["positions"]["nonmanifold"], 0)

    def test_transform_roundoff_cannot_hide_a_collinear_face(self):
        points = [[0, 0, 0], [1, 1, 1], [3, 3, 3], [0, 0, 1]]
        for extra in ([], [TETRA[1]]):
            with self.subTest(extra=extra):
                h, b, _ = fixture(points, TETRA + extra)
                h["nodes"][0]["scale"] = [0.1, 0.2, 0.3]
                self.out = self.root / f"scale-{len(extra)}"
                r = self.run_case(h, b, repair=True)
                self.assertEqual("failed", r["status"])
                for key in ("indexed", "positions"):
                    self.assertEqual(1, r[key]["degenerate"])
                self.assertIsNone(r["candidate"])
                self.assertFalse((self.out / "candidate.glb").exists())

    def test_material_and_primitive_seams(self):
        h, b, _ = fixture(faces=[TETRA[0]])
        h["materials"].append({})
        h["meshes"][0]["primitives"].append(
            dict(h["meshes"][0]["primitives"][0], material=1)
        )
        r = self.run_case(h, b)
        self.assertEqual(3, r["seams"]["primitive_split"])
        self.assertEqual(3, r["seams"]["material_split"])
        self.assertEqual(0, r["seams"]["node_split"])

    def test_manifold_sparse_mapping(self):
        h, b, view = fixture(POINTS + [POINTS[0]], [[4, 2, 1], *TETRA[1:]])
        h["extensionsUsed"] = ["EXT_mesh_manifold"]
        patch_at = view(bytes([0]))
        patch_with = view(bytes([0, 0]))
        sparse = dict(
            count=1,
            indices={"bufferView": patch_at, "componentType": 5121},
            values={"bufferView": patch_with},
        )
        h["accessors"] += [
            dict(h["accessors"][3], sparse=sparse),
            dict(bufferView=patch_at, componentType=5121, count=1, type="SCALAR"),
            dict(bufferView=patch_with, componentType=5123, count=1, type="SCALAR"),
        ]
        h["meshes"][0]["extensions"] = {
            "EXT_mesh_manifold": dict(
                manifoldPrimitive={"indices": 4, "attributes": {"POSITION": 0}},
                mergeIndices=5,
                mergeValues=6,
            )
        }
        r = self.run_case(h, b)
        self.assertEqual(1, r["manifold_mappings"][0]["merged_corners"])
        b[h["bufferViews"][patch_with]["byteOffset"]] = 1
        with self.assertRaisesRegex(ValueError, "mapping"):
            self.run_case(h, b)

    def test_readback_rejects_even_closed_changed_geometry(self):
        h, b, _ = fixture(faces=TETRA + [TETRA[0]])
        with (
            patch(
                "mesh_repair_advanced.glb._retained",
                return_value=np.array(TETRA, dtype=np.int32)[:, ::-1],
            ),
            self.assertRaisesRegex(ValueError, "readback"),
        ):
            self.run_case(h, b, repair=True)
        self.assertFalse((self.out / "candidate.glb").exists())

    def test_corrupt_copy_withheld(self):
        from mesh_repair_advanced import glb

        original = glb._patch

        def corrupt(*args):
            raw = bytearray(original(*args))
            raw[raw.find(PNG) + 3] ^= 1
            return bytes(raw)

        h, b, _ = fixture(faces=TETRA + [TETRA[0]])
        with (
            patch.object(glb, "_patch", corrupt),
            self.assertRaisesRegex(ValueError, "readback"),
        ):
            self.run_case(h, b, repair=True)
        self.assertEqual(list(self.out.iterdir()), [])

    def test_no_external_reads_or_unsafe_structures(self):
        h, b, _ = fixture()
        for key, patches in (
            ("buffers", {"uri": "../outside.bin"}),
            ("images", {"uri": "https://invalid.test/image.png"}),
            ("nodes", {"children": [0]}),
            ("nodes", {"scale": [1, 0, 1]}),
            ("nodes", {"mesh": -1}),
            ("accessors", {"count": 2**52}),
            ("accessors", {"byteOffset": 2**50}),
            ("bufferViews", {"byteStride": 3}),
            ("bufferViews", {"byteLength": len(b) + 1}),
            ("textures", {"source": 123}),
        ):
            doc = deepcopy(h)
            doc[key][0].update(patches)
            with self.subTest(key=key, patches=patches), self.assertRaises(ValueError):
                self.run_case(doc, b)
        self.assertFalse(self.out.exists())
        struct.pack_into("<f", b, 0, float("nan"))
        with self.assertRaisesRegex(ValueError, "Non-finite"):
            self.run_case(h, b)

    def test_cli_errors_and_report_escaping(self):
        stdout = io.StringIO()
        self.src.write_bytes(b"glTF")
        with redirect_stdout(stdout):
            self.assertEqual(main([str(self.src), "--json"]), 2)
        self.assertEqual(json.loads(stdout.getvalue())["status"], "error")
        import sys

        if sys.platform == "win32":
            return
        self.src = self.root / "<script>.glb"
        h, b, _ = fixture(faces=TETRA[:1])
        self.src.write_bytes(encode(h, bytes(b)))
        with redirect_stdout(io.StringIO()):
            self.assertEqual(main([str(self.src), "--out-dir", str(self.out)]), 1)
        html = (self.out / "report.html").read_text(encoding="utf-8")
        self.assertNotIn("<script>", html)
        self.assertIn("&lt;script&gt;", html)
        self.assertIn("default-src 'none'", html)
        link = self.root / "alias.glb"
        link.symlink_to(self.src)
        with self.assertRaisesRegex(ValueError, "symlink"):
            run_glb(link)
