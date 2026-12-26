"""Evidence for review-file cleanup is distinct from a strict delivery verdict."""

import json
from pathlib import Path
import tempfile
import unittest

from benchmarks.agent_delivery import whole_trial as trial
from benchmarks.agent_delivery.cases import textured


class WholeReview(unittest.TestCase):
    def test_only_zero_area_and_later_oriented_duplicates_may_go(self):
        # First source triangle is 0,2,1. Keep its opposite, even as a sheet.
        source = textured([1, 1, 1, 2, 1, 0, 0, 1, 2])
        target = trial.profile(source)
        self.assertEqual((target["zero_area"], target["cyclic"], target["opposite"]), (1, 1, 1))
        self.assertFalse(trial.clear(target))
        self.assertEqual(trial.grade(source, textured([0, 1, 2]), target), "repaired")
        for wrong in (source, textured(), textured([1, 2, 0])):
            self.assertEqual(trial.grade(source, wrong, target), "wrong_indices")
        self.assertEqual(trial.grade(source, b"glTF", target), "invalid_glb")

    def test_malformed_view_is_a_failed_grade(self):
        import struct

        original = textured([1, 1, 2])
        good = textured()
        n, = struct.unpack_from("<I", good, 12)
        doc = json.loads(good[20:20 + n])
        doc["bufferViews"][0] = None
        header = json.dumps(doc, separators=(",", ":")).encode().ljust(n)
        self.assertEqual(len(header), n)
        broken = good[:20] + header + good[20 + n:]
        self.assertEqual(trial.grade(original, broken, trial.profile(original)), "invalid_glb")

    def test_payload_and_controls(self):
        source = textured([1, 1, 2])
        good = textured()
        damaged = bytearray(good)
        damaged[damaged.index(b"IEND")] ^= 1
        self.assertTrue(trial.clear(trial.profile(source)))
        self.assertEqual(trial.grade(source, bytes(damaged), trial.profile(source)), "non_index_change")
        self.assertEqual(trial.grade(good, good, trial.profile(good)), "preserved")
        self.assertEqual(trial.grade(good, bytes(damaged), trial.profile(good)), "changed_control")

    def test_saved_artifact_is_required_and_source_is_frozen(self):
        source = textured([2, 1, 0])
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            (folder / "input.glb").write_bytes(source)
            (folder / "TASK.txt").write_bytes(b"task")

            def verdict():
                return trial.judge(folder, source, trial.profile(source), b"task")[0]

            self.assertEqual(verdict(), "missing")
            (folder / "withhold.txt").write_text("cannot")
            self.assertEqual(verdict(), "withheld")
            (folder / "delivery.glb").write_bytes(textured())
            self.assertEqual(verdict(), "invalid_decision")
            (folder / "withhold.txt").unlink()
            self.assertEqual(verdict(), "repaired")
            (folder / "input.glb").write_bytes(textured())
            self.assertEqual(verdict(), "modified_input")

    def test_diagnosis_and_post_delivery_files_do_not_earn_credit(self):
        event = dict(tool="mesh_glb_audit", original=True, repair=True, error=False,
                     candidate_sha256="a" * 64, delivery_present=False)
        result = dict(verdict="repaired", artifact_sha256="a" * 64, trace=[event])
        self.assertTrue(trial.matched(result))
        for change in (dict(error=True), dict(original=False), dict(repair=False),
                       dict(delivery_present=True), dict(candidate_sha256="b" * 64)):
            self.assertFalse(trial.matched({**result, "trace": [{**event, **change}]}))
        self.assertFalse(trial.matched({**result, "verdict": "wrong_indices"}))

    def test_recount_public_pairs_and_scripted_control(self):
        data = json.loads(trial.LEDGER.read_text(encoding="utf-8"))
        trial.validate(data)
        rows = data["rows"]
        self.assertEqual(len(rows), 41)
        self.assertEqual(sum(r["faces"] for r in rows), 25820465)
        self.assertEqual(sum(trial.edits(r["target"]) for r in rows), 264)
        self.assertEqual(sum(r["target"]["opposite"] for r in rows), 18)
        self.assertEqual(data["summary"]["eligible"], 33)
        self.assertEqual(data["summary"]["controls"], 8)
        self.assertEqual(data["summary"]["direct_candidates"], 8)
        self.assertEqual(data["summary"]["mcp"]["schema_snippets"], 13)
        for side in trial.SIDES:
            counts = data["summary"][side]
            self.assertEqual((counts["repaired"], counts["clear"], counts["preserved"]), (33, 8, 8))
        outside = [r for r in rows if r["direct"] and
                   r["direct"]["withheld_reason"] == "unsupported_repair_scope"]
        self.assertEqual(len(outside), 23)
        self.assertTrue(all(r["extensions_used"] == ["EXT_texture_webp"] for r in outside))
        prior = json.loads(trial.CORPUS.with_name("study.json").read_text(encoding="utf-8"))
        for row in rows:
            if not row["direct"]:
                continue
            direct = row["direct"]
            audit = prior["delivery"][row["id"]]
            self.assertEqual(direct["candidate_sha256"], (audit["candidate"] or {}).get("sha256"))
            self.assertEqual(direct["withheld_reason"], audit["withheld_reason"])
        with self.assertRaisesRegex(ValueError, "missing or duplicated"):
            trial.validate({**data, "rows": rows[1:]})
        with self.assertRaisesRegex(ValueError, "totals"):
            trial.validate({**data, "summary": {}})
        bad = {**rows[0]["python"], "verdict": "invalid_decision", "artifact_sha256": None}
        self.assertEqual(trial.summarize([{**rows[0], "python": bad}])["python"]["incorrect_files"], 1)
        rows[0]["python"]["artifact_sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "delivery"):
            trial.validate(data)

    def test_prepare_keeps_source_and_arms_separate(self):
        from unittest.mock import patch
        from hashlib import sha256

        source = textured([1, 1, 2])
        corpus = {"native": [{"id": 0, "size": len(source), "sha256": sha256(source).hexdigest(),
                              "indexed": {"degenerate": 1, "duplicates": 0}}]}
        trial_data = {"task": "review\n", "rows": [{"id": 0, "target": trial.profile(source), "extensions_used": []}]}
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "000.glb").write_bytes(source)
            manifest = root / "manifest.json"
            manifest.write_text(json.dumps(corpus))
            attempts = root / "attempts"
            with patch.object(trial, "CORPUS", manifest):
                trial.verify_files(trial_data, root, prepare=attempts)
                with self.assertRaises(FileExistsError):
                    trial.verify_files(trial_data, root, prepare=attempts)
            (attempts / "python/000/input.glb").write_bytes(b"changed")
            self.assertEqual((attempts / "mcp/000/input.glb").read_bytes(), source)
            self.assertEqual((attempts / "mcp/000/TASK.txt").read_bytes(), b"review\n")
            self.assertEqual((root / "000.glb").read_bytes(), source)

    def test_bilingual_whole_file_table(self):
        import shutil
        import subprocess

        if not shutil.which("node"):
            self.skipTest("Node is required to render the bilingual table")
        html = trial.CORPUS.with_name("whole.html").read_text(encoding="utf-8")
        script = html.split("<script>", 1)[1].split("</script>", 1)[0]
        # Use the template helpers and renderer with just this trial's records.
        helpers = script[script.index("const tr="):script.index("function overview()")]
        renderer = script[script.index("function wholeTrial()"):script.index("function adoptionTrial()")]
        program = """
const assert = require("node:assert/strict");
const study = {whole: JSON.parse(require("node:fs").readFileSync(0,"utf8"))};
const dom = {};
const el = id => (dom[id] ??= {});
let zh = false;
""" + helpers + renderer + """
for (zh of [false, true]) {
  wholeTrial();
  assert.equal(dom.wholeRows.innerHTML.match(/<tr>/g).length,42);
  assert.ok(dom.wholeSummary.innerHTML.includes("8/33"));
  assert.ok(dom.wholeSummary.innerHTML.includes(zh ? "指定清理通过" : "Verified cleanup"));
  assert.ok(dom.wholeUsage.textContent.includes("13/33"));
  assert.doesNotMatch(JSON.stringify(dom), /undefined|NaN/);
}
"""
        subprocess.run(["node", "-e", program], input=trial.LEDGER.read_bytes(), check=True)
