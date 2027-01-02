"""X5 record framing and cleanup adequacy tests."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import cleanup_adequacy as study, fixed_buffer, guard_program, native, partial_buffer as cuts  # noqa: E402


class CleanupStudy(unittest.TestCase):
    def setUp(self):
        self.jobs = list(guard_program.cases())
        files = fixed_buffer.fixture_sources(cuts.FIXTURE, cuts.IMPORTS)
        subject = fixed_buffer.subject(fixed_buffer.fixture_inputs(cuts.FIXTURE, native.ROOT), files)
        units, trials, self.scope = guard_program.prepare(files, subject)
        self.data = units["data"]
        self.outputs = {k: row[1] for k, row in zip(("baseline", *guard_program.SITES), trials, strict=True)}
        for name, _, raw in study.variants(files["guard.rs"], self.jobs):
            self.outputs[name] = raw

    def test_timing_and_debt_mutations_hide_from_count_checks(self):
        rows = study.report(self.scope, self.data, self.outputs)["results"]
        for key, failures, omitted in (("localFirst", 264, "no_drops"), ("debtLast", 132, "no_debt")):
            self.assertEqual(rows[key]["exact"]["failures"], failures)
            self.assertEqual(rows[key]["exact"], rows[key]["restored"])
            self.assertEqual(rows[key]["counts"]["status"], "survived")
            self.assertEqual(rows[key][omitted]["status"], "survived")
            i = rows[key]["exact"]["first"]["input"]
            self.assertIn(self.jobs[i].exit, (0, 1) if key == "localFirst" else (2,))
        self.assertEqual(rows["destroy"]["counts"]["failures"], 580)
        self.assertEqual(rows["stagedAsFull"]["events"]["status"], "survived")
        self.assertEqual(rows["stagedAsFull"]["exact"]["failures"], 450)
        self.assertEqual(rows["inclusive"]["exact"]["status"], "survived")

    def test_unknown_does_not_decode_as_empty_cleanup(self):
        unknown = cuts.Cut(0, 0, 0, False, 3)
        done = cuts.Cut(0, 0, 0, False, cuts.NORMAL)
        self.assertNotEqual(study.read(unknown.observe(), [unknown]), study.read(done.observe(), [done]))
        for job, other in ((done, unknown), (unknown, done)):
            with self.assertRaisesRegex(ValueError, "changed cleanup exit"):
                study.read(other.observe(), [job])

    def test_empty_slots_leave_nothing_to_reorder(self):
        for cap in (0, 1):
            cut = cuts.Cut(cap, 2, 2, True, cuts.ABORT)
            raw = cut.observe()
            self.assertEqual(raw == study.amend(raw, "debtLast"), cap == 0)
        with self.assertRaises(ValueError):
            study.amend(raw, "other")

    def test_partial_or_malformed_observations(self):
        for tag in (cuts.NORMAL, cuts.UNWIND, cuts.ABORT, cuts.UNKNOWN):
            job = cuts.Cut(2, 4, 2, True, tag)
            raw = job.observe()
            for wrong in [*(raw[:i] for i in range(len(raw))), raw + b"\0", b"\xff" + raw[1:],
                          raw[:3] + b"\xff" + raw[4:]]:
                with self.subTest(tag=tag, wrong=wrong), self.assertRaises(ValueError):
                    study.read(wrong, [job])

    def test_replay_requires_all_trials_and_the_same_guard(self):
        good = study.report(self.scope, self.data, self.outputs)
        rows = {study.PHASE: good, guard_program.PHASE: self.scope}
        study.validate(rows)
        for key in ("subject", "guard", "results"):
            with self.assertRaises(ValueError):
                study.validate(rows | {study.PHASE: good | {key: None}})
        with self.assertRaises(ValueError):
            study.validate(rows | {guard_program.PHASE: {}})
        del self.outputs["baseline"]
        with self.assertRaises(ValueError):
            study.report(self.scope, self.data, self.outputs)


if __name__ == "__main__":
    unittest.main()
