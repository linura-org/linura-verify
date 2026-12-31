"""G1 historical replay remains available when the experimental simulation is withheld."""

from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import native, platform_checks as checks, release_coverage, replay, repository, trust  # noqa: E402
from tools.evidence import canonical  # noqa: E402


class PlatformUse(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.checker = replay.identity(checks.inputs(native.ROOT))
        cls.matrix, cls.requests = checks.matrix(cls.checker)
        cls.trials = {(t["approved"]["launch"]["slots"], label): t
                      for label, t in checks.controls(cls.requests)}

    def test_exact_matrix_all_gates_pending_per_configuration(self):
        pin, labels = release_coverage.inventory()
        self.assertEqual(len(self.matrix), 2)
        self.assertTrue(set(repository.RELEASE_GATES + ("Q13", "Q20")).issubset(labels))
        self.assertEqual(len(labels), 28)
        for request in self.requests:
            config = dict(request)
            scope = config.pop("scope")
            row = self.matrix[scope]
            self.assertEqual(row["qualification"], "INCONCLUSIVE")
            self.assertEqual(row["pending"], labels)
            context = row["context"]
            self.assertEqual(context["inventory"], pin)
            self.assertEqual(context["configuration"], trust.digest(canonical(config)))
            self.assertEqual(scope, trust.digest(canonical(context)))
        changed, _ = checks.matrix("0"*64)
        self.assertTrue(set(changed).isdisjoint(self.matrix))

    def test_withdrawal_affects_only_matching_launch(self):
        small, larger = self.requests
        small_output = [11, 10, 13, 12, None, None]
        large_output = [11, 12, 10, 41, None, None]
        self.assertEqual(checks.inspect(self.trials[2, "two-slots"]), [small_output, small_output])
        self.assertEqual(checks.inspect(self.trials[3, "two-slots"]), [large_output, None])
        self.assertEqual(checks.results(larger), large_output)
        self.assertEqual(checks.results(small), small_output)
        self.assertEqual(checks.inspect(self.trials[3, "just-enough"]), [large_output, large_output])

    def test_temporal_and_request_boundary(self):
        for width in checks.WIDTHS:
            baseline = checks.inspect(self.trials[width, "stable"])
            self.assertIsNotNone(baseline[0])
            self.assertEqual(checks.inspect(self.trials[width, "revalidate"]), baseline)
            for label in ("one-short", "absent", "expired", "future", "older-sample", "clock-rollback",
                          "rotated", "old-epoch", "wrong-scope", "action", "different-input", "different-schedule"):
                self.assertEqual(checks.inspect(self.trials[width, label]), [baseline[0], None], label)
            for label in ("no-start", "forbidden", "incomplete", "uninitialized"):
                self.assertEqual(checks.inspect(self.trials[width, label]), [None, None], label)
            ordered = self.trials[width, "different-schedule"]
            self.assertEqual(checks.results(ordered["approved"]), checks.results(ordered["request"]))

    def test_replay_needs_no_measurements_or_prior_result(self):
        details, (first, transitions, cold) = checks.corpus(self.checker)
        self.assertEqual((details["controls"], details["denied"]), (40, 33))
        self.assertEqual(len(transitions[0]["trials"]), 40)
        self.assertEqual(cold[0], dict(history=self.requests[::-1], trials=[]))
        self.assertEqual(cold[1][0], first[1][0][::-1])
        self.assertNotIn(b"available", canonical(cold[0]))
        self.assertNotIn(b"checked", canonical(cold[0]))
        if sys.platform == "linux":
            from tools import isolate
            self.assertEqual(isolate.OUTPUTS["LaunchReplay.lean"], ("answers.json",))
        self.assertTrue({"lean/LaunchUse.lean", "lean/Workgroup.lean", "lean/LaunchReplay.lean",
                         "tools/benchmark.py", "tools/platform_checks.py", "tools/workgroup.py"}
                        .isdisjoint(native.CONSUMER_INPUTS))

    def test_measurements_require_ordered_public_replay_and_all_gates(self):
        details, _ = checks.corpus(self.checker)
        observed = {name: deepcopy(details) for name in checks.PHASES}
        for name in ("r0.cold", "r0.direct_store", "r0.stored", "r0.evaluate"):
            observed[name] = {}
        checks.validate(observed)
        for missing in observed:
            with self.assertRaises(ValueError):
                checks.validate({k: v for k, v in observed.items() if k != missing})
        early = {"r0.cold": {}, **observed}
        with self.assertRaises(ValueError):
            checks.validate(early)
        changed = deepcopy(details)
        changed["scopes"][self.requests[0]["scope"]]["pending"].remove("Q20")
        other = self.requests[1]["scope"]
        self.assertIn("Q20", changed["scopes"][other]["pending"])
        self.assertEqual(changed["scopes"][other], details["scopes"][other])
        with self.assertRaises(ValueError):
            checks.validate({**observed, **dict.fromkeys(checks.PHASES, changed)})
