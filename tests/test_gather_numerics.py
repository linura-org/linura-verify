"""G2 checks arithmetic stage, residue and active lanes separately."""

from collections import Counter
from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import gather_numerics as g, workgroup as grid  # noqa: E402


class Numerics(unittest.TestCase):
    def test_exact_and_wrapping_boundary(self):
        for x, y, expected in ((127, 1, (0, 255, 255)), (127, 2, (2, 0, 0)), (128, 0, (1, 0, 0)),
                               (255, 255, (1, 0, 253)), (85, 85, (0, 255, 255)), (86, 86, (2, 0, 2))):
            self.assertEqual(g.mix(x, y), bytes(expected))
        for bad in (-1, 256, True, 2.0, None):
            with self.assertRaises(ValueError):
                g.mix(bad, 0)
            with self.assertRaises(ValueError):
                g.mix(0, bad)

    def test_every_scalar_and_overflow_stage(self):
        outcomes = Counter()
        for x in range(256):
            for y in range(256):
                tag, checked, wrapped = g.mix(x, y)
                outcomes[tag] += 1
                carry, low = divmod(x+x, 256)
                carry2, value = divmod(low+y, 256)
                self.assertEqual(tag, 1 if carry else 2 if carry2 else 0)
                self.assertEqual(checked, 0 if tag else value)
                self.assertEqual(wrapped, value)
        self.assertEqual(outcomes, {0: 16512, 1: 32768, 2: 16256})

    def test_actual_peer_and_spare_capacity(self):
        # The second lane wraps within its group. The third uses padding.
        k = grid.launch([127, 1, 127], 2, pad=2, spare=1)
        for mixed in (False, True):
            events = grid.schedule(k, interleaved=mixed)
            self.assertEqual(g.answer(k, events),
                             ("ok", bytes([0, 0, 0, 255, 255, 0, 129, 129, 2, 0, 0, 3, 0, 0])))
            self.assertEqual(g.answer(dict(k, pad=1), events),
                             ("ok", bytes([0, 1, 0, 255, 255, 0, 129, 129, 0, 255, 255, 3, 0, 0])))
        one = grid.launch([85, 86], 1, pad=0)
        self.assertEqual(g.answer(one, grid.schedule(one)), ("ok", bytes([0, 0, 0, 255, 255, 2, 0, 2])))
        self.assertEqual(g.answer(grid.launch([], 4, pad=7, spare=1), []), ("ok", bytes([0, 1, 3, 0, 0])))

    def test_invalid_profiles_and_rejected_schedules_withhold_numbers(self):
        k = grid.launch([128], 2, pad=0)
        a, b, x, y = grid.schedule(k)
        for launch, events, reason in ((k, [a, x, b, y], "barrier"), (k, [a, b, x], "incomplete"),
                                       (dict(k, slots=1), [], "launch"), (dict(k, input=[256]), [], "byte"),
                                       (dict(k, pad=256), [a, b, x, y], "byte")):
            self.assertEqual(g.answer(launch, events), (reason, bytes([g.FAULTS.index(reason)])))
        for bad in (True, -1):
            with self.assertRaises(ValueError):
                g.answer(dict(k, input=[bad]), [])

    def test_reject_substitutions_without_changing_wrapped_result(self):
        data, _ = g.corpus()
        good = data["lean"]
        start = 3*g.SCALARS
        for pos, replacement in ((3*(127*256+2), 1), (3*(128*256), 0), (3*(255*256+255)+1, 253),
                                 (start, 1), (start+1, 0), (start+2+4*3, 0)):
            self.assertNotEqual(good[pos], replacement)
            changed = good[:pos] + bytes([replacement]) + good[pos+1:]
            with self.assertRaises(ValueError):
                g.compare(good, changed)
        for bad in (good[:-1], good+b"x", data["rust"]):
            with self.assertRaises(ValueError):
                g.compare(good, bad)

    def test_corpus_and_measurements(self):
        data, counts = g.corpus()
        self.assertEqual(counts, dict(ok=323, fit=43, overflow=280, launch=11, budget=1, lane=2,
                                      duplicate=2, barrier=4, incomplete=2, byte=2))
        self.assertEqual(len(data["lean"]) - len(data["rust"]), 24)
        self.assertEqual(len(data["tiles"]), 6850)
        scope = g.measurement(g.sources(g.native.ROOT), data, counts)
        first, second = g.PHASES
        g.validate({first: scope, second: scope})
        with self.assertRaises(ValueError):
            g.validate({first: scope})
        for key in ("subject", "batch", "pairs", "results"):
            changed = deepcopy(scope)
            changed[key] = "a"*64
            with self.assertRaises(ValueError):
                g.validate({first: changed, second: changed})
            with self.assertRaises(ValueError):
                g.validate({first: scope, second: changed})
