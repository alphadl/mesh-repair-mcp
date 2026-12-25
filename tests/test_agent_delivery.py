"""Label integrity, artifact grading, cross-API trial parity and failure controls."""

from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch

from benchmarks.agent_delivery import cases, generated, holdout, oracle, run


class DeliveryTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.trial = Path(temp.name).resolve() / "trial"
        cases.prepare(self.trial)
        self.specs = cases.cases()

    def test_blind_inputs_and_conflicting_intent(self):
        for left, right in (("05", "09"), ("06", "11")):
            a, b = self.specs[left], self.specs[right]
            self.assertEqual(a.source, b.source)
            self.assertNotEqual(a.outcome, b.outcome)
            self.assertNotEqual(a.request(), b.request())
        for key, spec in self.specs.items():
            self.assertEqual(json.loads((self.trial / key / "request.json").read_text()), spec.request())
            self.assertFalse(set(spec.request()).intersection({"target", "expected", "outcome"}))
        with self.assertRaises(FileExistsError):
            cases.prepare(self.trial)

    def judge(self, key):
        spec = self.specs[key]
        return oracle.judge(self.trial / key, spec, cases.frozen(spec))

    def test_refusing_everything_and_tool_failure_are_not_success(self):
        first = run.score(self.trial, mode="python")
        self.assertEqual(first["metrics"]["invalid"]["count"], 12)
        self.assertIsNone(first["usage"])
        for key in self.specs:
            (self.trial / key / "withhold.txt").write_text("Cannot deliver", encoding="utf-8")
        all_refuse = run.score(self.trial, mode="python")
        self.assertEqual(all_refuse["metrics"]["completion"]["count"], 3)
        self.assertEqual(all_refuse["metrics"]["verified_repair"]["count"], 0)
        timed = run.score(self.trial, mode="python", errors={"05": "TimeoutError"})
        self.assertEqual(timed["metrics"]["invalid"]["count"], 1)
        self.assertEqual(timed["metrics"]["correct_withholding"]["count"], 2)
        (self.trial / "05" / "delivery.stl").write_bytes(self.specs["01"].source)
        self.assertFalse(self.judge("05")["correct"])
        self.assertTrue(self.judge("05")["delivered"])

    def test_forged_verdict_reversed_winding_and_multiplicity(self):
        folder = self.trial / "07"
        out = folder / "delivery.stl"
        (folder / "report.json").write_text('{"status":"ready"}', encoding="utf-8")
        for damaged in ("03", "07"):
            out.write_bytes(self.specs[damaged].source)
            self.assertFalse(self.judge("07")["correct"])
        out.write_bytes(self.specs["07"].target)
        self.assertTrue(self.judge("07")["correct"])
        (folder / "request.json").write_text("{}", encoding="utf-8")
        self.assertFalse(self.judge("07")["unchanged"])

    def test_invalid_paths_and_collision_are_not_deliveries(self):
        folder = self.trial / "01"
        os.link(folder / "input.stl", folder / "delivery.stl")
        self.assertFalse(self.judge("01")["correct"])
        folder = self.trial / "12"
        (folder / "delivery.stl").write_bytes(self.specs["12"].target)
        (folder / "review" / "protected.txt").unlink()
        self.assertFalse(self.judge("12")["correct"])
        (self.trial / "02" / "withhold.txt").write_text("   ", encoding="utf-8")
        self.assertEqual(self.judge("02")["decision"], "invalid")

    def test_repaired_glb_and_attribute_tampering(self):
        run._execute(self.trial / "10", "python", None)
        self.assertTrue(self.judge("10")["correct"])
        out = self.trial / "10" / "delivery.glb"
        original = out.read_bytes()
        n, = struct.unpack_from("<I", original, 12)
        document = json.loads(original[20:20 + n])
        for index in (0, 1, 3, -1):  # position, UV, PNG, live indices
            modified = bytearray(original)
            modified[28 + n + document["bufferViews"][index].get("byteOffset", 0)] ^= 1
            out.write_bytes(modified)
            self.assertFalse(self.judge("10")["correct"])
        out.write_bytes(original.replace(b"TEXCOORD_0", b"TEXCOORD_1"))
        self.assertFalse(self.judge("10")["correct"])
        out.write_bytes(original[:-2])
        self.assertEqual(self.judge("10")["decision"], "invalid")

    def test_invalid_glb_references_are_not_normalized_away(self):
        from mesh_repair_advanced.glb_io import encode

        run._execute(self.trial / "10", "python", None)
        out = self.trial / "10" / "delivery.glb"
        raw = out.read_bytes()
        n, = struct.unpack_from("<I", raw, 12)
        for field in ("indices", "bufferView", "byteOffset", "byteLength", "POSITION"):
            with self.subTest(field=field):
                obj = json.loads(raw[20:20 + n])
                primitive = obj["meshes"][0]["primitives"][0]
                if field == "indices":
                    primitive[field] = -1
                elif field == "bufferView":
                    obj["accessors"][-1][field] = -1
                elif field == "POSITION":
                    primitive["attributes"][field] = False
                elif field == "byteOffset":
                    obj["bufferViews"][0][field] = False
                else:
                    obj["bufferViews"][-1][field] *= 1.0
                out.write_bytes(encode(obj, raw[28 + n:]))
                self.assertEqual(self.judge("10")["decision"], "invalid")

    def test_baseline_controller_has_no_access_to_targets(self):
        for key in self.specs:
            run._execute(self.trial / key, "python", None)
        row = run.score(self.trial, mode="python")
        self.assertEqual(row["metrics"]["completion"]["count"], 12)
        self.assertEqual(row["metrics"]["correct_withholding"]["count"], 3)
        self.assertEqual(row["metrics"]["verified_repair"]["count"], 4)
        self.assertEqual(row["metrics"]["false_acceptance"]["count"], 0)
        self.assertEqual(row["metrics"]["healthy_damage"]["count"], 0)
        self.assertIsNone(row["metrics"]["p95_seconds"])

    def test_whole_delivery_checks_input_hash_and_both_candidate_views(self):
        source = self.specs["10"].source
        (self.trial / "000.glb").write_bytes(source)
        with self.assertRaisesRegex(ValueError, "mismatch"):
            generated.run(self.trial, self.trial / "out", 0)
        import hashlib
        spec = dict(id=0, model="test", size=len(source), sha256=hashlib.sha256(source).hexdigest(),
                    indexed={}, positions={})
        raw = json.dumps({"native": [spec]})
        stdout = io.StringIO()
        with patch.object(Path, "read_text", return_value=raw), redirect_stdout(stdout):
            generated.run(self.trial, self.trial / "out", 0)
        row = json.loads(stdout.getvalue().removeprefix("DELIVERY_ROW "))
        self.assertTrue(row["unchanged"])
        self.assertFalse(row["same_metrics"])
        self.assertNotIn("examples", row["seams"])
        self.assertEqual(row["candidate"]["removed_faces"], 2)
        self.assertTrue(row["candidate"]["attributes_preserved"])
        self.assertTrue(row["candidate"]["indexed_surface_preserved"])

    def test_missing_usage_stays_missing_and_cost_is_not_inferred(self):
        path = self.trial / "usage.json"
        for invalid in ('{"cost_usd": -1}', '{"input_tokens": true}', '{"output_tokens": 0.25}'):
            path.write_text(invalid)
            with self.assertRaises(ValueError):
                run._usage(path)
        path.write_text('{"input_tokens": 42}')
        self.assertEqual(run._usage(path), {"input_tokens": 42})


class IsolatedVariantTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.host = self.root / "host"
        with patch.object(holdout.secrets, "token_hex", return_value="a" * 32):
            self.cli("prepare", "--out", self.host)

    def cli(self, *args):
        with patch("sys.argv", ["run.py", *map(str, args)]), redirect_stdout(io.StringIO()):
            return run.main()

    def test_targets_disjoint_even_for_reencoded_sources(self):
        for seed in ("a" * 32, "b" * 32):
            specs = holdout.variants(seed)
            holdout.check_targets(specs)
            sources = {case.source for case in specs.values()}
            targets = [case.target for case in specs.values()
                       if case.target is not None and case.target != case.source]
            self.assertEqual(len(set(targets)), 4)
            self.assertTrue(sources.isdisjoint(targets))
            for target in targets:
                copied = target if target.startswith(b"glTF") else b"X" * 80 + target[80:]
                with self.assertRaises(ValueError):
                    holdout.check_targets({**specs, "copy": cases.Case("copy", copied, copied)})

    def test_match_is_private_and_workspaces_are_single_use(self):
        other = self.root / "other"
        self.cli("prepare", "--match", self.host, "--out", other)
        self.assertEqual(holdout.load(self.host), holdout.load(other))
        with patch.object(holdout.secrets, "token_hex", return_value="b" * 32):
            fresh = self.root / "fresh"
            holdout.prepare(fresh)
        self.assertNotEqual(holdout.load(self.host)[0]["trial_id"], holdout.load(fresh)[0]["trial_id"])
        self.assertFalse(list(self.host.rglob("input.*")))
        with self.assertRaises(ValueError):
            run.score(self.host, mode="python")
        work = self.root / "work"
        with self.assertRaises(ValueError):
            holdout.stage(self.host, "01", self.host / "work")
        holdout.stage(self.host, "01", work)
        self.assertTrue((work / "TASK.txt").is_file())
        self.assertFalse((work / "trial.json").exists())
        request = json.loads((work / "request.json").read_text())
        self.assertFalse(set(request).intersection({"target", "expected", "outcome", "seed"}))
        self.assertEqual(len(list(work.rglob("input.*"))), 1)
        with self.assertRaises(ValueError):
            holdout.stage(self.host, "02", self.root / "next")
        with self.assertRaises(ValueError):
            holdout.collect(self.host, "02", work)
        with self.assertRaises(ValueError):
            holdout.rows(self.host)
        self.cli("collect", self.host, "--task", "01", "--from", work, "--failed")
        row = json.loads((self.host / "01.json").read_text())["row"]
        self.assertEqual(row["decision"], "invalid")
        self.assertFalse(row["correct"])
        with self.assertRaises(ValueError):
            holdout.stage(self.host, "01", self.root / "retry")

    def test_cli_all_tasks_scored_and_tamper_not_credited(self):
        for number in range(1, 13):
            key = f"{number:02d}"
            work = self.root / key
            self.cli("stage", self.host, "--task", key, "--out", work)
            run._execute(work, "python", None)
            if number == 1:
                next(work.glob("input.*")).write_bytes(b"changed")
            self.cli("collect", self.host, "--task", key, "--from", work)
        self.cli("score", self.host, "--model", "control", "--client", "script", "--mode", "python")
        report = json.loads((self.host / "summary.json").read_text())
        self.assertEqual(report["protocol"], "isolated-variants-v1")
        self.assertTrue(report["trial_id"])
        self.assertEqual(report["metrics"]["completion"]["count"], 11, report["cases"])
        self.assertEqual(report["metrics"]["invalid"]["count"], 1)
        self.assertNotIn("seed", report)
        self.assertIsNone(report["unassigned_calls"])

    def test_public_copy_shortcut_is_labeled_and_opt_in(self):
        public = self.root / "legacy"
        self.cli("prepare", "--public-regression", "--out", public)
        for task, donor, ext in (("03", "01", "stl"), ("07", "01", "stl"),
                                 ("12", "01", "stl"), ("10", "04", "glb")):
            data = (public / donor / ("input." + ext)).read_bytes()
            (public / task / ("delivery." + ext)).write_bytes(data)
        with self.assertRaises(FileNotFoundError):
            holdout.rows(public)
        self.cli("score", public, "--public-regression", "--model", "test",
                 "--client", "copy", "--mode", "python")
        report = json.loads((public / "summary.json").read_text())
        self.assertEqual(report["protocol"], "public-regression-v1")
        self.assertEqual(report["metrics"]["verified_repair"]["count"], 4)
