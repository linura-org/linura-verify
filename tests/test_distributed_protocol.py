"""Adversarial controls for the bounded E8 protocol model."""

from copy import deepcopy
from pathlib import Path
import json
import subprocess
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import distributed_protocol as protocol  # noqa: E402


class DistributedProtocol(unittest.TestCase):
    def test_next_slot_duplicate_and_rejection_statuses(self):
        first = protocol.command(0, [1])
        status, log = protocol.deliver([], first)
        self.assertEqual(status, "stored")
        status, same = protocol.deliver(log, first)
        self.assertEqual((status, same), ("duplicate", log))
        for bad, expected in ((protocol.command(2, [2]), "gap"),
                              (protocol.command(0, [9]), "conflict"),
                              (protocol.command(0, [1], 2), "epoch-conflict")):
            status, unchanged = protocol.deliver(log, bad)
            self.assertEqual(status, expected)
            self.assertEqual(unchanged, log)

    def test_repair_never_overwrites_a_conflicting_prefix(self):
        history = [protocol.command(0, [1]), protocol.command(1, [])]
        good = protocol.repair(history, [history[:1], history])
        self.assertTrue(good["safe"])
        self.assertEqual(good["target"], history)
        fork = protocol.repair(history, [[history[0]], [protocol.command(0, [8])]])
        self.assertFalse(fork["safe"])
        self.assertEqual(fork["target"], [])

    def test_campaign_has_positive_and_negative_controls(self):
        rows, results = protocol.campaign()
        self.assertEqual(len(rows), 9)
        self.assertEqual(len(results), len(rows))
        self.assertGreater(sum(item["safe"] for item in results), 0)
        self.assertGreater(sum(not item["safe"] for item in results), 0)
        changed = deepcopy(rows)
        changed[0]["replicas"][0][0]["payload"][0] ^= 1
        self.assertNotEqual(protocol.digest(rows), protocol.digest(changed))

    def test_inputs_are_not_mutated_and_invalid_shapes_fail(self):
        rows, _ = protocol.campaign()
        before = deepcopy(rows)
        protocol.observe(rows[0])
        self.assertEqual(rows, before)
        for bad in ([{"slot": True, "payload": [], "epoch": 1}],
                    [{"slot": 0, "payload": [256], "epoch": 1}],
                    [{"slot": 0, "payload": [], "epoch": 0}]):
            with self.assertRaises(ValueError):
                protocol.replay(bad)

    def test_cli_is_bounded_and_reports_only_diagnostic_fields(self):
        result = subprocess.run([sys.executable, "-I", "-B", protocol.__file__],
                                check=True, capture_output=True, text=True, timeout=15)
        report = json.loads(result.stdout)
        self.assertEqual(report["format"], protocol.FORMAT)
        self.assertTrue(report["diagnostic_only"])
        self.assertEqual(set(report), {"format", "cases", "safe", "rejected", "corpus",
                                       "observations", "diagnostic_only"})

