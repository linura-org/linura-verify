"""Check which scanner guarantees detect mutations on identical inputs."""

from hashlib import sha256
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import field_sequence as scan, native, scan_adequacy as study  # noqa: E402

FILES, _, SUBJECT = scan.subject_inputs(native.ROOT)
SOURCE = FILES["sequence.rs"]
CONTROLS = study.variants(SOURCE)
DATA, ORIGINAL, RESET, IGNORE = scan.corpus()
SCOPE = dict(subject=SUBJECT, corpus=sha256(DATA).hexdigest(),
             expected=sha256(ORIGINAL).hexdigest(), **scan.COUNTS)
OUTPUTS = dict(original=ORIGINAL, reset=RESET, ignore=IGNORE,
               clear=study.clear_errors(ORIGINAL), both=study.clear_errors(RESET))


class ScanAdequacy(unittest.TestCase):
    def test_interventions_change_only_the_designated_sites(self):
        for changed, base in (("clear", "original"), ("both", "reset")):
            edit = b"    if end.is_err() { fields.clear(); }\n"
            self.assertEqual(CONTROLS[changed].count(edit), 1)
            self.assertEqual(CONTROLS[changed].replace(edit, b""), CONTROLS[base])
        for raw in (SOURCE + SOURCE, SOURCE.replace(b"Report { fields, end }", b"unreachable!()")):
            with self.assertRaises(ValueError):
                study.variants(raw)

    def test_identical_failure_sets_expose_different_guarantees(self):
        mask, details = study.prepare(SCOPE, DATA, CONTROLS, OUTPUTS)
        self.assertEqual(len(mask), 2 * study.TOTAL)
        self.assertEqual(mask[::2], mask[1::2])
        self.assertEqual(sum(mask[::2]), 2062)
        results = details["results"]
        for name, invisible in (("reset", "fields_only"), ("clear", "terminal_only")):
            self.assertEqual(results[name][invisible]["status"], "survived")
            exact = results[name]["exact"]
            self.assertEqual(exact, results[name]["restored"])
            self.assertEqual(exact["first"]["input"], 31)
            self.assertEqual(exact["failures"], 2062)
        self.assertEqual(results["ignore"]["fields_only"]["failures"], 20)
        self.assertEqual(results["ignore"]["terminal_only"]["failures"], 1180)
        self.assertEqual(results["both"]["exact"]["failures"], 2062)

    def test_preserve_success_and_failure_positions(self):
        original = study.read(ORIGINAL)
        clear = study.read(OUTPUTS["clear"])
        self.assertEqual(original[31], (b"\x03" + bytes(7), b"\x00\x00\x02" + bytes(3)))
        self.assertEqual(clear[31], (b"", original[31][1]))
        self.assertEqual(study.read(RESET)[31], (original[31][0], bytes(6)))
        for (fs, end), actual in zip(original, clear, strict=True):
            if end[0] == 4:
                self.assertEqual(actual, (fs, end))

    def test_missing_stale_and_malformed_records(self):
        for raw in (ORIGINAL[:-1], ORIGINAL + bytes(6), b"\x05" + ORIGINAL[1:],
                    b"\x04\x01" + ORIGINAL[2:], b"\x03" * 7):
            with self.assertRaises(ValueError):
                study.read(raw)
        for changes in (dict(clear=ORIGINAL), dict(ignore=RESET), dict(both=RESET)):
            with self.assertRaises(ValueError):
                study.prepare(SCOPE, DATA, CONTROLS, OUTPUTS | changes)

    def test_measurement_requires_all_observed_arms(self):
        details = study.prepare(SCOPE, DATA, CONTROLS, OUTPUTS)[1]
        rows = {name: SCOPE for name in scan.PHASES}
        rows[study.PHASE] = json.loads(json.dumps(details))
        study.validate(rows)
        for missing in rows:
            with self.assertRaises(ValueError):
                study.validate(rows | {missing: {}})
        rows[study.PHASE]["results"]["clear"]["exact"]["first"]["input"] = 0
        with self.assertRaises(ValueError):
            study.validate(rows)


if __name__ == "__main__":
    unittest.main()
