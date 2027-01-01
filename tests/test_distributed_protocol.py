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

    def test_one_missing_publication_withholds_the_entire_batch(self):
        history = [protocol.command(0, []), protocol.command(1, [1], 2)]
        logs = [history, [], history[:1]]
        flags = [[False, False], [True, True], [False, True]]
        batch, result = protocol.publish(history, logs, flags)
        self.assertEqual(batch["history"], [[1, []], [2, [1]]])
        self.assertEqual(result, [[[[1], [2, 1]], 2]] * 3)
        flags[-1][-1] = False
        self.assertIsNone(protocol.publish(history, logs, flags)[1])
        flags[-1][-1] = True
        logs[-1] = [history[0], protocol.command(1, [1], 3)]
        self.assertIsNone(protocol.publish(history, logs, flags)[1])
        self.assertIsNone(protocol.publish(history[:1], [history], [[True]])[1])

    def test_validate_the_whole_input_before_any_refusal(self):
        item = protocol.command(0, [1])
        other = protocol.command(0, [2])
        for bad in ([{}], [dict(item, extra=0)], [dict(item, slot=True)],
                    [dict(item, epoch=256)], [dict(item, payload=[0] * (protocol.MAX_BYTES + 1))]):
            with self.assertRaises(ValueError):
                protocol.publish([item], [[other], bad], [[True], [True]])
        for malformed in ([], [item], [True, False], [1]):
            with self.assertRaises(ValueError):
                protocol.publish([item], [[other], []], [[True], malformed])
        with self.assertRaises(ValueError):
            protocol.deliver([dict(item, slot=1)], item)
        with self.assertRaises(ValueError):
            protocol.replay([item] * (2 * protocol.MAX_SLOTS + 1))
        with self.assertRaises(ValueError):
            protocol.repair([item], [[]] * (protocol.MAX_PEERS + 1))
        with self.assertRaises(ValueError):
            protocol.publish([], [], [])
        _, unchanged = protocol.deliver([item], item)
        unchanged[0]["payload"][0] = 9
        self.assertEqual(item["payload"], [1])

    def test_inclusive_limits_and_replay_after_publication(self):
        history = [protocol.command(i, [255] * protocol.MAX_BYTES, 255) for i in range(protocol.MAX_SLOTS)]
        ready = [True] * protocol.MAX_SLOTS
        _, complete = protocol.publish(history, [[]] * protocol.MAX_PEERS, [ready] * protocol.MAX_PEERS)
        _, again = protocol.publish(history, [history] * protocol.MAX_PEERS,
                                    [[False] * protocol.MAX_SLOTS] * protocol.MAX_PEERS)
        self.assertEqual(complete, again)
        self.assertEqual(len(complete), protocol.MAX_PEERS)
        self.assertEqual(complete[-1][-1], protocol.MAX_SLOTS)

    def test_reject_stale_publication_or_changed_replica_link(self):
        packet, expected, scope = protocol.prepare()
        self.assertEqual(len(json.loads(packet)), 398)
        self.assertEqual(json.loads(expected).count(None), 61)
        rows = {name: dict(subject=scope["replica"]) for name in protocol.replicas.PHASES}
        rows[protocol.PHASE] = scope
        protocol.validate(rows)
        for key in rows:
            with self.assertRaises(ValueError):
                protocol.validate(rows | {key: {}})
        with self.assertRaises(ValueError):
            protocol.validate(rows | {protocol.PHASE: scope | {"published": True}})


if __name__ == "__main__":
    unittest.main()
