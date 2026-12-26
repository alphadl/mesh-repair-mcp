"""Validate the published files against the pinned whole-asset cohort."""

import copy
import json
import shutil
import subprocess
import unittest

from benchmarks.agent_delivery import review_trial as checks


class ReviewStudy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ledger = json.loads(checks.trial.LEDGER.read_bytes())
        cls.data = checks.read_studies(cls.ledger)

    def test_comparison_and_pilot(self):
        old, new = [self.data[x]["summary"] for x in ("reference", "review")]
        self.assertEqual((8, 33), (old["verified"], new["verified"]))
        self.assertEqual(new, dict(repairs=33, verified=33, controls=8, unchanged_controls=8,
                                   with_residual_flags=25, ready=0, unchanged_inputs=41))
        pilot = self.data["pilot"]
        self.assertEqual([1, 11], sorted(r["id"] for r in pilot["rows"] if r["matched"]))
        self.assertEqual(2, sum(r["matched"] for r in pilot["rows"] if r["arm"] == "0.9.0-guide"))

    def test_rejects_mismatched_evidence(self):
        for field, value in (("delivery_status", "ready"), ("residual_risks", []),
                             ("unchanged", False), ("source_sha256", "0" * 64)):
            broken = copy.deepcopy(self.data["review"])
            broken["rows"][1][field] = value
            with self.assertRaises(ValueError):
                checks.validate(broken, self.ledger)
        pilot = copy.deepcopy(self.data["pilot"])
        pilot["rows"][0]["matched"] = True
        with self.assertRaises(ValueError):
            checks.check_pilot(pilot, self.ledger, self.data["review"])

    @unittest.skipUnless(shutil.which("node"), "Node is required to render the tables")
    def test_bilingual_comparison(self):
        html = checks.trial.CORPUS.with_name("whole.html").read_text(encoding="utf-8")
        script = html.split("<script>", 1)[1].split("</script>", 1)[0]
        helpers = script[script.index("const tr="):script.index("function overview()")]
        renderer = script[script.index("function reviewTrial()"):script.index("function wholeTrial()")]
        program = """
const assert = require("node:assert/strict");
const study = JSON.parse(require("node:fs").readFileSync(0,"utf8"));
const dom = {};
const el = id => (dom[id] ??= {});
let zh = false;
""" + helpers + renderer + """
for (zh of [false, true]) {
  reviewTrial();
  assert.equal(dom.copyRows.innerHTML.match(/<tr>/g).length,42);
  for (let r of ["8/33","33/33","8/8","41/41"]) assert.ok(dom.copyResults.innerHTML.includes(r));
  assert.ok(dom.copyLead.textContent.includes("25/33"));
  assert.ok(dom.pilotLead.textContent.includes("2/3"));
  assert.ok(dom.copyLead.textContent.includes(zh ? "人工复核" : "human review"));
  assert.doesNotMatch(JSON.stringify(dom), /undefined|NaN/);
}
"""
        subprocess.run(["node", "-e", program], input=json.dumps(self.data).encode(), check=True)
