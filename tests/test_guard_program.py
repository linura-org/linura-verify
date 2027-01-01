"""Source and interruption coverage for the composed B1/B3 guard."""

from dataclasses import replace
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import fixed_buffer, guard_program as guard, native, owner_program, partial_buffer as cuts  # noqa: E402


class GuardProgram(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        files = fixed_buffer.fixture_sources(cuts.FIXTURE, cuts.IMPORTS)
        cls.files = files
        cls.source = files["guard.rs"]
        cls.subject = fixed_buffer.subject(fixed_buffer.fixture_inputs(cuts.FIXTURE, native.ROOT), files)
        cls.units, cls.trials, cls.details = guard.prepare(files, cls.subject)

    def test_sites_are_independent_and_surroundings_are_fixed(self):
        for choices in product((False, True), repeat=len(guard.SITES)):
            code = self.source
            for (base, edit), selected in zip(guard.SITES.values(), choices, strict=True):
                if selected:
                    code = code.replace(base, edit)
            expected = dict(zip(guard.SITES, choices, strict=True))
            expected = {key: (flag if key == "inclusive" else not flag) for key, flag in expected.items()}
            self.assertEqual(guard.project(code), expected)
        for old, new in ((b"issued += 1", b"issued += 2"), (b"id: issued,", b"id: fuel,"),
                         (b"buffer.push(token)", b"buffer.push(token).map_err(|t| t)"),
                         (b"self.0.take()", b"self.0.replace(token)"),
                         (b"forget(buffer)", b"drop(buffer)"), (b"panicking()", b"is_finished()"),
                         (b"let mut pending = None;", b"let mut pending = None; let pending = None;")):
            edited = self.source.replace(old, new)
            self.assertNotEqual(edited, self.source)
            with self.assertRaises(ValueError):
                guard.project(edited)
        for bad in (b"", self.source * 2, self.trials[1][0]):
            with self.assertRaises(ValueError):
                list(guard.trials(bad))

    def test_original_trials_and_wider_counter(self):
        baseline, equivalent, limited = [row for _, row in self.trials[:3]]
        data, answer = cuts.corpus()[:2]
        self.assertEqual(baseline, equivalent)
        self.assertEqual(baseline[:len(answer)], answer)
        self.assertEqual(limited[:len(answer)], answer)
        self.assertNotEqual(limited, baseline)
        self.assertEqual(self.units["data"][:len(data)], data)
        self.assertEqual(len(set(guard.cases())), 1340)
        self.assertEqual(self.details["changed"], dict(baseline=0, inclusive=0, fullRange=40,
                         localFirst=264, stagePositive=900, keepStaged=450, keepReturned=250,
                         unwindLocal=174, destroy=580))
        expected = b"".join(bytes([i < 2]) + row for i, (_, row) in enumerate(self.trials))
        self.assertEqual(self.units["reply"], expected)
        for output, (source, _) in zip(json.loads(self.units["packet"]), self.trials, strict=True):
            self.assertEqual(output.pop("owner"), owner_program.Parser(self.files["owned.rs"]).extract())
            self.assertEqual(output, guard.project(source))

    def test_last_byte_first_unpublished_or_rejected(self):
        for tag in (cuts.NORMAL, cuts.UNWIND, cuts.ABORT):
            full = cuts.Cut(254, 255, 255, False, tag)
            staged = replace(full, capacity=255, attempts=254, stage=True)
            complete = replace(full, capacity=255)
            self.assertEqual(full.observe()[:4], bytes([cuts.FULL, 255, 0, 254]))
            self.assertEqual(staged.observe()[:4], bytes([cuts.STAGED, 255, 0, 254]))
            self.assertEqual(complete.observe()[:4], bytes([cuts.COMPLETE, 0, 0, 255]))
            self.assertEqual(full.observe()[4:], staged.observe()[4:])
            events = bytes(range(255, 0, -1))
            end = bytes([tag, 0, 255]) + events if tag == cuts.ABORT else bytes([tag, 255]) + events + b"\0"
            self.assertTrue(full.observe().endswith(end))
            self.assertTrue(complete.observe().endswith(end))
            early = guard.predict(full, "fullRange")
            self.assertEqual(early[:4], bytes([cuts.COMPLETE, 0, 128, 127]))

    def test_same_drop_count_can_hide_a_reversed_declaration(self):
        for cut in (cuts.Cut(4, 4, 2, True, cuts.UNWIND), cuts.Cut(2, 4, 4, False, cuts.NORMAL)):
            clean = cut.observe()
            reordered = guard.predict(cut, "localFirst")
            self.assertEqual(clean[:-4], reordered[:-4])
            self.assertEqual(clean[-4:], bytes([3, 2, 1, 0]))
            self.assertEqual(reordered[-4:], bytes([2, 1, 3, 0]))
            with self.assertRaisesRegex(ValueError, "wrong ownership"):
                cut.inspect(reordered)
            self.assertEqual(guard.predict(cut, "unwindLocal") == clean, cut.exit == cuts.NORMAL)

    def test_missing_local_does_not_change_termination_or_transfer_to_slots(self):
        for cut, name in ((cuts.Cut(4, 4, 2, True, cuts.ABORT), "keepStaged"),
                          (cuts.Cut(2, 4, 3, False, cuts.ABORT), "keepReturned")):
            lost = guard.predict(cut, name)
            self.assertEqual(lost[1:], bytes([0, 1, 2, 1, 2, 2, 0, 2, 2, 1]))
            self.assertEqual(lost[0], cut.observe()[0])
            self.assertEqual(guard.predict(cut, "destroy"), cut.observe())
            for tag in (3, 255):
                unknown = replace(cut, exit=tag)
                self.assertEqual(guard.predict(unknown, name), lost[:6] + b"\xff")
                self.assertEqual(guard.predict(unknown, "unwindLocal"), unknown.observe())

    def test_cross_phase_binding(self):
        data, answer = cuts.corpus()[:2]
        row = dict(subject=self.subject, corpus=sha256(data).hexdigest(),
                   expected=sha256(answer).hexdigest(), **cuts.COUNTS)
        observed = {key: row for key in cuts.FIXTURE.phases()}
        observed[owner_program.PHASE] = guard.owner_scope(self.files["owned.rs"])
        observed[guard.PHASE] = self.details
        guard.validate(observed)
        for key in observed:
            with self.assertRaisesRegex(ValueError, "stale cleanup"):
                guard.validate(observed | {key: observed[key] | {"subject": "0"*64}})
        with self.assertRaisesRegex(ValueError, "stale cleanup"):
            guard.validate(observed | {guard.PHASE: self.details | {"changed": {}}})
        with self.assertRaisesRegex(ValueError, "different cleanup buffer"):
            guard.prepare(self.files | {"owned.rs": b""}, self.subject)


if __name__ == "__main__":
    unittest.main()
