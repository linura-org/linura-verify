"""Ensure the X5 comparison preserves each E5 crash and also the old endpoints."""

from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import log_adequacy as study, native, prefix_log  # noqa: E402


class LogAdequacy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.trials = list(prefix_log.trials())
        cls.scope, _ = prefix_log.measurement(native.ROOT, *prefix_log.inputs())
        cls.inputs = study.sources()
        cls.data, cls.variants, cls.raw, cls.report = study.prepare(cls.scope, cls.inputs)
        cls.rows = {name: [json.loads(row) for row in output.splitlines()] for name, output in cls.raw.items()}

    def test_domain_and_every_cut_against_previous_pop_oracle(self):
        self.assertEqual(len(self.trials), 1302)
        self.assertEqual(sum(len(t["steps"]) for t in self.trials), 3312)
        data = iter(self.data)

        def block():
            return [next(data) for _ in range(next(data))]

        for t, frames in zip(self.trials, self.rows["original"], strict=True):
            self.assertEqual([block(), block(), next(data), next(data), block()],
                             [t["old"], t["batch"], t["staged"], int(t["published"]), t["steps"]])
            self.assertEqual(study.endpoints(frames), prefix_log.trace(t))
            for stop in range(1, len(t["steps"]) + 1):
                prefix = dict(t, steps=t["steps"][:stop])
                self.assertEqual(frames[2*stop:2*stop+2], prefix_log.trace(prefix)[2:4])
        self.assertIsNone(next(data, None))

    def test_invalid_fuel_and_torn_publication(self):
        case = dict(old=[], batch=[7, 8], published=False, staged=1, steps=[0, 1])
        for bad in (dict(steps=[-1]), dict(steps=[True]), dict(steps=[256]), dict(steps=[1]*256),
                    dict(published=True), dict(staged=3), dict(old=[False]), dict(batch=[-1])):
            with self.assertRaises(ValueError):
                study.encode(case | bad)

    def test_mutations_are_distinct_and_commute(self):
        self.assertEqual(set(self.variants), {"original", "expose", "skip", "both"})
        self.assertEqual(len(set(self.variants.values())), 4)
        src = self.variants["original"]
        for bad in (src + src, src.replace(b"self.snapshot()", b""), src.replace(b"fuel.min", b"")):
            with self.assertRaises(ValueError):
                study.variants(bad)
        for t, good, expose, skip, both in zip(self.trials, *self.rows.values(), strict=True):
            self.assertEqual(good[:2] + good[-2:], both[:2] + both[-2:])
            for index, fuel in enumerate(t["steps"], start=1):
                i = 2 * index
                self.assertEqual(good[i], expose[i])
                self.assertEqual(skip[i], both[i])
                self.assertEqual(good[i+1], skip[i+1])
                self.assertEqual(expose[i+1], good[i] if fuel == 0 else good[i+1])
                self.assertEqual(both[i+1], skip[i] if fuel == 0 else good[i+1])
                if fuel == 1:
                    self.assertEqual(skip[i], skip[i-2])

    def test_hidden_witnesses_are_equal_at_all_six_endpoints(self):
        results = self.report["results"]
        self.assertEqual(results["original"]["complete"]["failures"], 0)
        self.assertEqual(results["skip"]["visible"]["failures"], 0)
        self.assertEqual(results["expose"]["durable"]["failures"], 0)
        for name, index, steps, total, hidden in (("expose", 26, [0, 1], 312, 231),
                                                   ("skip", 27, [1, 0, 0, 2, 0], 468, 222),
                                                   ("both", 27, [1, 0, 0, 2, 0], 504, 222)):
            result = results[name]
            witness = result["hidden"]["first"]
            self.assertEqual(result["complete"]["failures"], total)
            self.assertEqual(result["hidden"]["failures"], hidden)
            self.assertEqual(result["endpoints"]["failures"], total - hidden)
            self.assertEqual(witness["input"], index)
            self.assertEqual(witness["schedule"],
                             dict(old=[], batch=[0], staged=1, published=False, steps=steps))
            self.assertNotEqual(witness["required"], witness["observed"])
            for key in ("required", "observed"):
                self.assertEqual(study.endpoints(witness[key]), [[0], [], [], [], [], []])

    def test_no_truncated_traces_or_pooled_interventions(self):
        good = self.rows["original"]
        for bad in (good[:-1], good * 2, [good[0][:-1], *good[1:]], self.rows["skip"]):
            with self.assertRaises(ValueError):
                study.compare(good, bad, self.trials, study.COUNTS["original"])
        for bad in (dict(corpus="0"*64), dict(expected="0"*64)):
            with self.assertRaises(ValueError):
                study.prepare(self.scope | bad, self.inputs)

    def test_bind_report_to_model_cuts_sources_and_witnesses(self):
        samples = dict.fromkeys(prefix_log.PHASES, self.scope)
        samples[study.PHASE] = json.loads(json.dumps(self.report))
        study.validate(samples)
        for missing in samples:
            with self.assertRaises(ValueError):
                study.validate({k: v for k, v in samples.items() if k != missing})
        modified = deepcopy(samples)
        modified[study.PHASE]["results"]["expose"]["hidden"]["first"]["schedule"]["steps"] = [False, 1]
        with self.assertRaises(ValueError):
            study.validate(modified)
        drifted = self.inputs | {"corpus.rs": self.inputs["corpus.rs"] + b"\n"}
        with self.assertRaises(ValueError):
            study.validate(samples | {study.PHASE: study.prepare(self.scope, drifted)[-1]})
        self.assertNotIn("tools/log_adequacy.py", native.CONSUMER_INPUTS)


if __name__ == "__main__":
    unittest.main()
