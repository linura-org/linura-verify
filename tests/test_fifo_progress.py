"""C2 bounded-service observations remain separate from C1 safety."""

from collections import Counter
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import evidence, fifo_history, fifo_progress as progress, native  # noqa: E402


class BoundedService(unittest.TestCase):
    def test_equal_values_keep_the_target_rank(self):
        observe = progress.observe
        trial = progress.controls()["deadline"]
        self.assertEqual(observe(trial), dict(result="covered", served=6, popped=[7, 7, 7], queue=[9]))
        early = observe(dict(trial, ticks=trial["ticks"][:5]))
        self.assertEqual(early, dict(result="short", served=None, popped=[7, 7], queue=[7, 9]))
        self.assertEqual(observe(progress.controls()["long"])["served"], 32)
        self.assertEqual(observe(progress.controls()["ignore-suffix"])["queue"], [])

    def test_observed_removal_does_not_imply_the_service_premise(self):
        cases = {k: progress.observe(c) for k, c in progress.controls().items()}
        self.assertEqual(cases["middle-gap"], dict(result="gap", served=4, popped=[7, 7], queue=[]))
        self.assertEqual(cases["short-served"]["served"], 1)
        self.assertEqual(cases["short-served"]["result"], "short")
        self.assertEqual(cases["stalled"], dict(result="gap", served=None, popped=[], queue=[7]))
        self.assertEqual(cases["rejected"], dict(result="full", served=None, popped=[], queue=[7]))
        for key in ("zero-capacity", "zero-gap", "invalid-seed"):
            self.assertEqual(cases[key], dict(result="invalid", served=None, popped=[], queue=[]))

    def test_cross_check_all_sliding_windows_and_c1_steps(self):
        trials = list(progress.exhaustive())
        self.assertEqual(len(trials), 4764)
        self.assertEqual(len({evidence.canonical(t) for t in trials}), len(trials))
        counts = Counter()
        for trial in trials:
            cap, ticks, gap = trial["capacity"], trial["ticks"], trial["gap"]
            rank = len(trial["ahead"])
            expected = progress.observe(trial)
            counts[expected["result"]] += 1
            self.assertEqual(len(ticks), (rank + 1) * gap)
            service = all("service" in ticks[i:i+gap] for i in range(len(ticks) - gap + 1))
            self.assertEqual(expected["result"], "covered" if service else "gap")
            pop_ticks = [i + 1 for i, t in enumerate(ticks) if t == "service"]
            self.assertEqual(expected["served"], pop_ticks[rank] if len(pop_ticks) > rank else None)
            if service:
                self.assertLessEqual(expected["served"], cap * gap)
            queue = tuple(trial["ahead"]) + (trial["item"],)
            popped = []
            for tick in ticks:
                if tick == "idle":
                    continue
                if tick == "service":
                    value = queue[0] if queue else None
                    if value is not None:
                        popped.append(value)
                    action = {"pop": {"value": value}}
                else:
                    action = {"push": dict(tick["offer"], ok=len(queue) < cap)}
                queue = fifo_history.transition(cap, queue, action)
                self.assertIsNotNone(queue)
            self.assertEqual(list(queue), expected["queue"])
            self.assertEqual(popped, expected["popped"])
        self.assertEqual(counts, {"covered": 324, "gap": 4440})

    def test_transcript_rejects_missing_or_invented_outcomes(self):
        case = progress.controls()["deadline"]
        row = dict(caseId=0, **progress.observe(case))
        raw = evidence.canonical(row)
        self.assertEqual(progress.compare([case], raw), {"covered": 1})
        for altered in (b"", raw[:-1], raw + raw, raw.replace(b'"caseId":', b'"caseId":0,"caseId":')):
            with self.assertRaises(ValueError):
                progress.compare([case], altered)
        for change in (dict(caseId=False), dict(served=2), dict(result="gap"),
                       dict(queue=[]), dict(popped=[7, 7]), dict(approved=True)):
            with self.assertRaises(ValueError):
                progress.compare([case], evidence.canonical(row | change))

    def test_measurement_integrity_and_scope(self):
        counts = dict(covered=327, gap=4442, short=3, invalid=3, full=1)
        cases = [*progress.exhaustive(), *progress.controls().values()]
        self.assertEqual(Counter(progress.observe(t)["result"] for t in cases), counts)
        row = dict(cases=4776, results=counts, subject="1"*64, corpus="2"*64, output="3"*64)
        progress.validate_measurement({"c2.service": row})
        with self.assertRaises(ValueError):
            progress.validate_measurement({"c1.histories": row})
        for change in (dict(cases=4776.0), dict(results=counts | {"full": True}),
                       dict(results=counts | {"gap": 0}), dict(output=""), dict(extra=True)):
            with self.assertRaises(ValueError):
                progress.validate_measurement({"c2.service": row | change})
        paths = {f"lean/{name}.lean" for name in progress.MODEL} | {"tools/fifo_progress.py"}
        self.assertTrue(paths.isdisjoint(native.CONSUMER_INPUTS))
