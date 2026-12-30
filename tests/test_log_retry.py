"""Retries after an ambiguous publication must never create a second entry."""

from hashlib import sha256
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import log_retry as retry, native  # noqa: E402


class LogRetry(unittest.TestCase):
    def test_exactly_one_slot_after_every_schedule(self):
        for row in retry.schedules():
            old = row["old"]
            slot = row["slot"]
            reply = retry.reference(row)
            for i, (status, visible) in enumerate(reply):
                published = 2 in row["cuts"][:i+1] and slot == len(old)
                self.assertEqual(visible, old + ([row["payload"]] if published else []))
                if slot < len(old):
                    self.assertEqual(status, 2 if old[slot] == row["payload"] else 3)
                elif slot > len(old):
                    self.assertEqual(status, 4)
                elif 2 in row["cuts"][:i]:
                    self.assertEqual(status, 2)
                else:
                    self.assertEqual(status, 0 if published else 1)

    def test_lost_reply_and_reused_payload(self):
        case = dict(old=[[7]], slot=1, payload=[7], cuts=[1, 2, 2])
        self.assertEqual(retry.reference(case), [[1, [[7]]], [0, [[7], [7]]], [2, [[7], [7]]]])
        self.assertEqual(len(retry.reference(case, blind=True)[-1][1]), 3)
        self.assertEqual(retry.reference(dict(case, slot=0, payload=[]))[-1], [3, [[7]]])

    def test_empty_batch_is_a_distinct_request(self):
        case = dict(old=[], slot=0, payload=[], cuts=[2, 1])
        self.assertEqual(retry.reference(case), [[0, [[]]], [2, [[]]]])
        for bad in (dict(slot=-1), dict(slot=True), dict(cuts=[False]), dict(cuts=[3])):
            with self.assertRaises(ValueError):
                retry.reference(case | bad)

    def test_measurement_integrity_and_isolation(self):
        data, answer = retry.corpus()
        details = dict(subject="3"*64, inputs=sha256(data).hexdigest(),
                       expected=sha256(answer).hexdigest(), cases=810)
        rows = dict.fromkeys(retry.PHASES, details)
        retry.validate(rows)
        for key in retry.PHASES:
            with self.assertRaises(ValueError):
                retry.validate({**rows, key: dict(details, cases=809)})
        self.assertNotIn("tools/log_retry.py", native.CONSUMER_INPUTS)
