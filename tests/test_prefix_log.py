"""Experimental single-writer crash schedules and comparison boundaries."""

from hashlib import sha256
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import native, prefix_log as log  # noqa: E402


class PrefixLog(unittest.TestCase):
    def test_exact_schedule_and_frame_order(self):
        cases, raw, count = log.inputs()
        rows = json.loads(cases)
        self.assertEqual(len(rows), count)
        self.assertEqual(len({json.dumps(r, sort_keys=True) for r in rows}), 1302)
        for t, line in zip(rows, raw.splitlines(), strict=True):
            stored, seen, left, again, clean, twice = json.loads(line)
            self.assertEqual(stored, t["old"] + t["batch"][:t["staged"]])
            self.assertEqual(seen, stored if t["published"] else t["old"])
            self.assertEqual(left, stored[:max(len(seen), len(stored)-sum(t["steps"]))])
            self.assertEqual([again, clean, twice], [seen]*3)

    def test_write_ahead_and_incomplete_recovery(self):
        case = dict(old=[1], batch=[7, 8, 9], published=False, staged=3, steps=[1, 1])
        self.assertEqual(log.trace(case), [[1, 7, 8, 9], [1], [1, 7], [1], [1], [1]])
        published = log.trace(dict(case, published=True))
        self.assertEqual(published, [[1, 7, 8, 9]] * 6)
        for change in (dict(staged=2, published=True), dict(steps=[-1]), dict(staged=True), dict(published=1)):
            with self.assertRaises(ValueError):
                log.trace(case | change)

    def test_no_truncation_or_extra_results(self):
        log.controls()
        _, raw, _ = log.inputs()
        for wrong in (raw[:-1], raw + raw, raw.replace(b"255", b"254", 1)):
            with self.assertRaises(ValueError):
                log.check(raw, wrong)

    def test_scope_and_consumer_separation(self):
        data, raw, count = log.inputs()
        scope = dict(subject="3"*64, corpus=sha256(data).hexdigest(),
                     expected=sha256(raw).hexdigest(), trials=count)
        rows = dict.fromkeys(log.PHASES, scope)
        log.validate(rows)
        for k in rows:
            with self.assertRaises(ValueError):
                log.validate({**rows, k: dict(scope, subject="7"*64)})
        with self.assertRaises(ValueError):
            log.validate(dict.fromkeys(log.PHASES, dict(scope, trials=count-1)))
        self.assertNotIn("tools/prefix_log.py", native.CONSUMER_INPUTS)
