"""G1 checks only an abstract launch and a synthetic schedule on the CPU."""

from collections import Counter
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import evidence, native, workgroup as grid  # noqa: E402


class Workgroups(unittest.TestCase):
    def test_bad_launch_and_schedule_reasons(self):
        expected = {
            "ok": {"group-first", "interleaved"},
            "barrier": {"skip-padding", "early-release", "another-group", "inactive-first"},
            "incomplete": {"missing-inactive-release", "missing-arrival"},
            "duplicate": {"duplicate-arrival", "duplicate-release"},
            "lane": {"unknown-group", "out-of-range"},
            "budget": {"schedule-budget"},
            "launch": {"too-few", "too-many", "zero-width", "no-groups", "short-shared", "excess-shared",
                       "width-limit", "short-output", "oversized-output", "padded-overflow", "empty-extra-group"},
        }
        cases = {name: grid.reference(k, events) for name, k, events in grid.examples()}
        self.assertEqual(len(cases), sum(map(len, expected.values())))
        for reason, names in expected.items():
            for name in names:
                self.assertEqual(cases[name], [reason, [11, 12, 10, 41, None, None] if reason == "ok" else []])

    def test_local_barrier_allows_other_groups_to_lag(self):
        k = grid.launch([2, 4, 8], 2, pad=0)
        a, b, x, y, c, d, z, w = grid.schedule(k)
        for events in ([d, c, z, a, b, w, y, x], [a, b, x, y, c, d, z, w]):
            self.assertEqual(grid.reference(k, events), ["ok", [4, 2, 0]])
        # Another group's arrival cannot substitute for the missing padded lane.
        self.assertEqual(grid.reference(k, [a, b, c, z, d, x, y, w]), ["barrier", []])
        self.assertEqual(grid.reference(k, [a, b, c, d, x, y, z]), ["incomplete", []])

    def test_width_one_empty_and_partial_last_tile(self):
        for size in (0, 1, 255, 256):
            data = list(range(size))
            k = grid.launch(data, 1)
            self.assertEqual(grid.reference(k, grid.schedule(k)), ["ok", data])
        for width in range(1, grid.SLOT_LIMIT + 1):
            for tail in range(1, width + 1):
                size = width + tail
                # Check the address equation separately from the oracle's slice rotation.
                k = grid.launch(list(range(size)), width, pad=321, spare=1)
                expected = []
                for i in range(size):
                    group, lane = divmod(i, width)
                    src = group * width + (lane + 1) % width
                    expected.append(src if src < size else 321)
                for mixed in (False, True):
                    self.assertEqual(grid.reference(k, grid.schedule(k, interleaved=mixed)), ["ok", expected + [None]])

    def test_all_orders_for_a_three_lane_group(self):
        for size in (2, 3):
            orders = [(k, events) for name, k, events in grid.trials() if name.startswith(f"perm-{size}-")]
            self.assertEqual(len(orders), 720)
            self.assertEqual(len({evidence.canonical(events) for _, events in orders}), 720)
            results = Counter()
            for k, events in orders:
                reason, values = grid.reference(k, events)
                results[reason] += 1
                valid = all(not e["release"] for e in events[:3])
                self.assertEqual(reason == "ok", valid)
                if valid:
                    self.assertEqual(values, [1, 999] if size == 2 else [1, 2, 0])
            self.assertEqual(results, {"ok": 36, "barrier": 684})

    def test_malformed_trials(self):
        k = grid.launch([7], 1)
        for wrong in (None, {}, dict(k, width=True), dict(k, capacity=-1), dict(k, input=[False]),
                      dict(k, input=[], extra=False), dict(k, groups="1")):
            with self.assertRaises(ValueError):
                grid.reference(wrong, [])
        for bad in (None, {"release": False}, grid.event(-1, 0), grid.event(0, True), grid.event(0, 0, 1)):
            with self.assertRaises(ValueError):
                grid.reference(k, [bad])

    def test_corpus_and_benchmark_integrity(self):
        raw, expected, results = grid.corpus()
        self.assertEqual(len(json.loads(raw)), 1772)
        self.assertEqual(results, dict(ok=382, barrier=1372, incomplete=2, duplicate=2, lane=2, budget=1, launch=11))
        self.assertEqual([json.loads(line)[0] for line in expected.splitlines()], list(range(1772)))
        scope = grid.measurement(grid.sources(ROOT), raw, expected, results)
        rows = {name: scope for name in grid.PHASES}
        grid.validate(rows)
        for name in rows:
            for change in (None, dict(scope, cases=1771), dict(scope, results=dict(results, budget=True)),
                           dict(scope, corpus="0" * 64), dict(scope, expected="1" * 64)):
                with self.assertRaises(ValueError):
                    grid.validate(rows | {name: change})
        with self.assertRaises(ValueError):
            grid.validate({key: dict(scope, subject="a" * 64) for key in rows})
        self.assertTrue(set(grid.sources(ROOT)).isdisjoint(native.CONSUMER_INPUTS))

    def test_truncated_substituted_and_stale_results_fail(self):
        _, expected, _ = grid.corpus()
        for bad, drift in ((expected[:-1], None), (expected.replace(b'"barrier"', b'"ok"', 1), None),
                           (expected, "WorkgroupTests.lean"), (expected, "grid.json")):
            with TemporaryDirectory() as tmp:
                work = Path(tmp) / "grid"

                def stage(name):
                    source = f"{name}.lean"
                    (work / source).write_bytes((ROOT / "lean" / source).read_bytes())
                    return source

                def execute(script, **kwargs):
                    if drift:
                        (work / drift).write_bytes(b"changed")
                    return bad

                with patch.object(native, "lean_tools", return_value=(stage, stage, None, execute)):
                    with self.assertRaisesRegex(ValueError, "G1 inputs changed|G1 schedule disagreement"):
                        grid.exercise(None, ROOT, work)


if __name__ == "__main__":
    unittest.main()
