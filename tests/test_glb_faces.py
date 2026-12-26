"""Trace each removed GLB face to its original index triplet and verify readback."""

import csv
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


MANY = [[0, 1, 1], *TETRA] + [[2, 1, 0]] * 24 + [[2, 3, 1]] * 6


class GLBFaceChanges(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.src = self.root / "source.glb"

    def write(self, faces, *, points=POINTS, opaque=True):
        h, b, _ = fixture(points, faces)
        h["nodes"].insert(0, {})
        h["scenes"][0]["nodes"] = [1]
        if not opaque:
            h["materials"][0]["alphaMode"] = "BLEND"
        self.src.write_bytes(encode(h, bytes(b)))

    def run_case(self, **options):
        raw = self.src.read_bytes()
        result = glb.run_glb(self.src, **options)
        self.assertEqual(raw, self.src.read_bytes())
        self.assertEqual(result, json.loads(Path(result["report_json"]).read_text()))
        html = Path(result["report_html"]).read_text(encoding="utf-8")
        self.assertNotIn(str(self.root), html)
        return result, html

    def test_both_policies_retain_source_ordinals(self):
        self.write([[0, 0, 1], *TETRA, [2, 1, 0]])
        for review, invalid, lang, title in (
            (True, "zero_area", "en", "Removed faces"),
            (False, "repeated_index", "zh", "已移除的面"),
        ):
            result, html = self.run_case(review=review, repair=True, lang=lang)
            data = result["candidate"]["face_changes"]
            copy = Path(result["candidate"]["path"]).read_bytes()
            self.assertEqual(parse(copy).parts[0].faces.tolist(), TETRA)
            self.assertEqual(data["coverage"], "complete")
            self.assertEqual(
                data["source_sha256"], sha256(self.src.read_bytes()).hexdigest()
            )
            self.assertEqual(data["candidate_sha256"], sha256(copy).hexdigest())
            self.assertEqual(data["node_id"], 1)
            for key in (
                "mesh_id",
                "primitive_id",
                "index_base",
                "moved_vertices",
                "added_faces",
                "max_displacement",
            ):
                self.assertEqual(data[key], 0)
            self.assertEqual(data["removed_by_reason"], {invalid: 1, "duplicate": 1})
            self.assertEqual(
                data["rows"],
                [
                    dict(
                        source_face_id=0,
                        vertex_ids=[0, 0, 1],
                        reason=invalid,
                        retained_source_face_id=None,
                        retained_candidate_face_id=None,
                    ),
                    dict(
                        source_face_id=5,
                        vertex_ids=[2, 1, 0],
                        reason="duplicate",
                        retained_source_face_id=1,
                        retained_candidate_face_id=0,
                    ),
                ],
            )
            self.assertIn(title, html)
            self.assertIn(data["candidate_sha256"], html)
            self.assertEqual(html.count("<title>#5</title>"), 3)
            self.assertIn("#1 → #0", html)
            self.assertNotIn("face_changes.csv", html)

    def test_review_distinguishes_winding_and_collinear_vertices(self):
        self.write(
            [[2, 1, 0], *TETRA, [0, 1, 2], [0, 1, 4]], points=POINTS + [[2, 0, 0]]
        )
        result, _ = self.run_case(review=True)
        rows = result["candidate"]["face_changes"]["rows"]
        self.assertEqual(
            [(r["source_face_id"], r["reason"]) for r in rows],
            [(1, "duplicate"), (6, "zero_area")],
        )
        self.assertEqual(rows[0]["retained_source_face_id"], 0)
        self.assertEqual(rows[1]["vertex_ids"], [0, 1, 4])

    def test_csv_complete_and_consistent_with_bounded_sample(self):
        self.write(MANY)
        report, html = self.run_case(review=True, lang="zh")
        data = report["candidate"]["face_changes"]
        self.assertEqual(data["source_faces"], len(MANY))
        self.assertEqual(data["candidate_faces"], len(TETRA))
        self.assertEqual(data["removed_faces"], 31)
        self.assertTrue(data["truncated"])
        self.assertEqual(len(data["rows"]), 24)
        self.assertIn('href="face_changes.csv"', html)
        self.assertIn(data["csv_sha256"], html)
        csv_path = Path(data["csv_path"])
        self.assertEqual(
            csv_path, Path(report["report_json"]).with_name("face_changes.csv")
        )
        self.assertEqual(sha256(csv_path.read_bytes()).hexdigest(), data["csv_sha256"])
        with csv_path.open(newline="", encoding="ascii") as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual(
            [int(r["source_face_id"]) for r in rows], [0, *range(5, len(MANY))]
        )
        for i, row in enumerate(rows):
            src = int(row["source_face_id"])
            self.assertEqual([int(row[k]) for k in ("v0", "v1", "v2")], MANY[src])
            self.assertEqual(row["reason"], "duplicate" if i else "zero_area")
            self.assertEqual(
                row["retained_source_face_id"],
                ("" if not i else "1" if i <= 24 else "4"),
            )
            self.assertEqual(
                row["retained_candidate_face_id"],
                ("" if not i else "0" if i <= 24 else "3"),
            )
            if i < 24:
                self.assertEqual(data["rows"][i]["source_face_id"], src)
        self.assertNotIn("<title>#34</title>", html)

    def test_inline_limit_noop_audit_and_refusals(self):
        self.write(TETRA + [TETRA[0]] * 24)
        report, html = self.run_case(repair=True)
        data = report["candidate"]["face_changes"]
        self.assertEqual(len(data["rows"]), 24)
        self.assertFalse(data["truncated"])
        self.assertIsNone(data["csv_path"])
        self.assertIsNone(data["csv_sha256"])
        self.assertNotIn("face_changes.csv", html)
        for faces, opaque, review in (
            (TETRA, True, True),
            (MANY, True, False),
            (MANY, False, True),
        ):
            self.write(faces, opaque=opaque)
            result, html = self.run_case(review=review)
            self.assertIsNone(result["candidate"])
            self.assertFalse(
                Path(result["report_json"]).with_name("face_changes.csv").exists()
            )
            self.assertNotIn("Removed faces", html)

    def test_exclusive_publication_and_rollback(self):
        self.write(MANY)
        sentinel = self.root / "other"
        sentinel.write_text("original")
        for name in ("face_changes.csv", "candidate.glb", "report.html"):
            directory = self.root / ("run-" + name)
            directory.mkdir()
            existing = directory / name
            if name == "face_changes.csv":
                existing.symlink_to(sentinel)
            else:
                existing.write_text("original")
            with patch.object(glb, "_new_directory", return_value=directory):
                with self.assertRaises(FileExistsError):
                    glb.run_glb(self.src, review=True)
            self.assertEqual(list(directory.iterdir()), [existing])
            self.assertEqual(existing.read_text(), "original")
            self.assertEqual(sentinel.read_text(), "original")

    def test_reordered_retained_set_rejected_before_publication(self):
        self.write(MANY)
        with patch.object(
            glb, "_retained", return_value=np.array(TETRA[::-1], dtype=np.int32)
        ):
            with self.assertRaisesRegex(ValueError, "source order"):
                glb.run_glb(self.src, repair=True)
        self.assertFalse(list(self.root.rglob("candidate.glb")))
        self.assertFalse(list(self.root.rglob("face_changes.csv")))

    def test_strict_reports_confirmed_witness_on_the_withheld_copy(self):
        points = np.vstack([POINTS, np.asarray(POINTS) + [0.16, 0.22, 0.13]])
        faces = np.vstack([TETRA, np.asarray(TETRA) + 4, TETRA[:1]])
        self.write(faces, points=points)
        report, html = self.run_case(strict=True, repair=True)
        self.assertIsNone(report["candidate"])
        verification = report["verification"]
        pair = verification["self_intersections"]["pairs"][0]
        self.assertTrue(pair["violation"])
        self.assertIn(verification["sha256"], html)
        self.assertIn("Withheld copy", html)
        self.assertIn("Confirmed intersections", html)
        self.assertIn(pair["relation"], html)
        self.assertIn(", ".join(map(str, pair["vertex_indices"][0])), html)
        self.assertIn(
            ", ".join(f"{x:.7g}" for x in pair["intersection_points"][0]), html
        )
        a, b = pair["faces"]
        self.assertEqual(html.count(f"<title>#{a} × #{b}</title>"), 3)

    def test_strict_keeps_near_contact_distinct_from_confirmed_witnesses(self):
        h, b, _ = fixture()
        h["scenes"][0]["nodes"].append(1)
        h["nodes"].append({"mesh": 0, "translation": [1 + 1e-11, 0, 0]})
        self.src.write_bytes(encode(h, bytes(b)))
        report, html = self.run_case(strict=True, lang="zh")
        self.assertEqual(report["delivery_status"], "needs_review")
        self.assertIn("接触情况不确定", html)
        self.assertIn("覆盖有限", html)
        self.assertIn("面片对示例", html)
        self.assertNotIn("受检几何中已确认的自交", html)
        self.assertNotIn("<polyline", html)
