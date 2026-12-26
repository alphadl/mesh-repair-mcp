"""Cross-check the public results before displaying them on the release site."""
from copy import deepcopy
import json
import unittest

from benchmarks.agent_delivery import strict_trial
from benchmarks.generated.study import read_replays


class TestStrictReplay(unittest.TestCase):
    def test_exact_cohort_and_negative_controls(self):
        cohort = json.loads(strict_trial.LEDGER.read_bytes())
        replay = read_replays(cohort)["strict"]
        self.assertEqual(len(replay["rows"]), 33)
        for key, value in (("candidate_sha256", "0" * 64), ("faces_checked", 0),
                           ("strict", "ready"), ("intersections", "pass")):
            with self.subTest(field=key):
                invalid = deepcopy(replay)
                invalid["rows"][0][key] = value
                with self.assertRaises(ValueError):
                    strict_trial.validate(invalid)
