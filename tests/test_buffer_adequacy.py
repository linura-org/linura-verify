"""Verify the paired X5 interventions, complete reports and refusal paths."""

from hashlib import sha256
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import buffer_adequacy as study, fixed_buffer as fixture, native  # noqa: E402

FILES = fixture.fixture_sources(fixture.FIXTURE, ())
SOURCE = FILES["fixed.rs"]
CONTROLS = study.variants(SOURCE)
SUBJECT = fixture.subject(fixture.fixture_inputs(fixture.FIXTURE, native.ROOT), FILES)
DATA, ORIGINAL, _, OVERWRITE, COUNTS = fixture.corpus()
OUTPUTS = dict(original=ORIGINAL, overwrite=OVERWRITE, zero=study.zeroed(ORIGINAL), both=study.zeroed(OVERWRITE))


class Adequacy(unittest.TestCase):
    def test_exact_rust_interventions(self):
        self.assertEqual(CONTROLS["original"], SOURCE)
        self.assertEqual(CONTROLS["overwrite"], list(fixture.controls(SOURCE))[1])
        for initial, changed in (("original", "zero"), ("overwrite", "both")):
            self.assertEqual(CONTROLS[changed].replace(b"return Err(0);", b"return Err(value);"), CONTROLS[initial])
        with self.assertRaises(ValueError):
            study.variants(SOURCE.replace(b"Err(value)", b"Err(0)"))

    def test_each_rejection_uses_the_current_state(self):
        records = study.read(OVERWRITE)
        self.assertEqual(len(records), 2055)
        self.assertEqual(records[0, 0, 0], dict(prior=[], after=[], offered=0, returned=0))
        self.assertEqual(records[256, 1, 1], dict(prior=[0], after=[13], offered=13, returned=13))
        self.assertEqual(records[256, 1, 2], dict(prior=[13], after=[26], offered=26, returned=26))
        self.assertEqual({r["offered"] for r in records.values()}, set(range(256)))

    def test_omissions_are_independent(self):
        raw, expected, scope = study.prepare(SUBJECT, CONTROLS, OUTPUTS)
        self.assertEqual(len(json.loads(raw)), 4 * 2055)
        pairs = json.loads(expected)
        self.assertEqual(len(pairs), 4 * 2055)
        for i, (name, counts) in enumerate(zip(OUTPUTS, ((0, 0, 0), (1543, 1543, 0),
                                                      (2047, 0, 2047), (2053, 1543, 2047)), strict=True)):
            results = scope["results"][name]
            self.assertEqual(results["exact"], results["restored"])
            observations = pairs[2055*i:2055*(i+1)]
            for key, failures, passes in zip(("exact", "preserve_only", "return_only"), counts,
                                             (all, lambda p: p[0], lambda p: p[1]), strict=True):
                row = results[key]
                self.assertEqual(row["failures"], failures)
                self.assertEqual(sum(not passes(p) for p in observations), failures)
                self.assertEqual(row["status"], "detected" if failures else "survived")
        self.assertEqual(scope["results"]["overwrite"]["exact"]["first"],
                         dict(input=(256, 1, 1), required=("00", 13), observed=("0d", 13)))
        self.assertEqual(scope["results"]["zero"]["exact"]["first"],
                         dict(input=(0, 0, 1), required=("", 13), observed=("", 0)))

    def test_shape_and_control_drift(self):
        for raw in (ORIGINAL[:-1], ORIGINAL + b"x", b"\x01" + ORIGINAL[1:],
                    ORIGINAL[:10] + b"\x01" + ORIGINAL[11:], ORIGINAL[:-1] + b"\x01"):
            with self.assertRaises(ValueError):
                study.read(raw)
        with self.assertRaises(ValueError):
            study.zeroed(OUTPUTS["zero"])
        with self.assertRaises(ValueError):
            study.prepare(SUBJECT, CONTROLS, OUTPUTS | {"both": ORIGINAL})

    def test_phase_and_parent_scope(self):
        scope = dict(subject=SUBJECT, corpus=sha256(DATA).hexdigest(), expected=sha256(ORIGINAL).hexdigest(), **COUNTS)
        observed = {name: scope for name in fixture.FIXTURE.phases()}
        result = study.prepare(SUBJECT, CONTROLS, OUTPUTS)[2]
        observed[study.PHASE] = result
        study.validate(observed)
        for name in observed:
            with self.assertRaises(ValueError):
                study.validate({k: v for k, v in observed.items() if k != name})
        for key in result:
            with self.assertRaises(ValueError):
                study.validate(observed | {study.PHASE: result | {key: None}})


if __name__ == "__main__":
    unittest.main()
