"""Both scalar extractors must match the independent operation templates."""

from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import a5, a6, native, scalar_pairs as pairs  # noqa: E402


class PairedForms(unittest.TestCase):
    def test_inventory_and_disconnected_item(self):
        for early, profile in ((False, a5), (True, a6)):
            raw = pairs.source(early)
            plan = pairs.inventory(raw, early)
            self.assertEqual(len(plan["program"]), 11)
            for before, after in ((b"9u8", b"8u8"), (b"v + 1u8", b"v - 1u8"),
                                  (b"v - 1i128", b"v - 2i128")):
                changed = profile.extract({"lib.rs": raw.replace(before, after)}, pairs.ROOTS)
                with self.assertRaises(ValueError):
                    pairs.check(changed, early)

    def test_missing_or_changed_rows(self):
        for early in (False, True):
            plan = pairs.inventory(pairs.source(early), early)
            for key in ("order", "roots", "program", "reachable"):
                value = deepcopy(plan)
                if key == "reachable":
                    value[key][pairs.ROOTS[0]] = []
                else:
                    value[key].pop()
                with self.assertRaises(ValueError):
                    pairs.check(value, early)

    def test_signed_and_unsigned_extremes(self):
        names = sorted([*pairs.ROOTS, pairs.EXTRA])
        grid, expected, _ = pairs.grid(names)
        for ty in pairs.TYPES:
            values, flags = grid[names.index("shift_" + ty)]
            self.assertEqual((min(values), max(values)), a5.bounds(ty))
            self.assertEqual(flags, [0, 1])
            if ty in ("u8", "i8"):
                self.assertEqual(len(set(values)), 256)
        self.assertEqual(expected.count(b"overflow\n"), 10)
        self.assertEqual(expected.count(b"underflow\n"), 10)
        self.assertEqual(len(expected.splitlines()), 1105)

    def test_differential_checks_are_required_and_private(self):
        _, expected, _ = pairs.grid(sorted([*pairs.ROOTS, pairs.EXTRA]))
        scope = dict(subject="3"*64, roots=10, cases=1105, expected=sha256(expected).hexdigest())
        rows = dict.fromkeys(pairs.PHASES, scope)
        pairs.validate(rows)
        for name in rows:
            with self.assertRaises(ValueError):
                pairs.validate({**rows, name: dict(scope, cases=1104)})
        self.assertNotIn("tools/scalar_pairs.py", native.CONSUMER_INPUTS)
