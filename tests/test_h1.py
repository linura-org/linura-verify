"""Frozen goals and bounded producer retries. Native checks exercise the actual kernel."""

from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import h1, native  # noqa: E402


class Search(unittest.TestCase):
    def setUp(self):
        self.goal = h1.Request("fixed")
        self.worker = Mock(return_value=b"proof")
        self.check = Mock(return_value="checked")

    def test_only_exact_candidate_checked_in_chain_is_returned(self):
        self.worker.side_effect = [b"a", b"b", b"c"]
        self.check.side_effect = ["kernel", "axiom", "checked"]
        packet, rows = h1.search(self.goal, self.worker, self.check)
        self.assertEqual(packet, b"c")
        self.assertEqual([call.args[0] for call in self.check.call_args_list], [b"a", b"b", b"c"])
        self.assertEqual([r["parent"] for r in rows], [None, 1, 2])
        for i, call in enumerate(self.worker.call_args_list):
            self.assertEqual(call.args[0], h1.Attempt(self.goal, i + 1, i or None, h1.BYTE_LIMIT - i))

    def test_no_retry_after_success_or_unknown_diagnostic(self):
        self.assertEqual(h1.search(self.goal, self.worker, self.check)[0], b"proof")
        self.check.return_value = "accepted"
        with self.assertRaisesRegex(ValueError, "unknown"):
            h1.search(self.goal, self.worker, self.check)
        self.assertEqual(self.worker.call_count, 2)

    def test_contradiction_stops_search(self):
        self.check.side_effect = ValueError("quarantined")
        with self.assertRaisesRegex(ValueError, "quarantined"):
            h1.search(self.goal, self.worker, self.check)
        self.worker.assert_called_once()

    def test_whole_chain_deadline_even_if_checker_returns_success(self):
        times = iter((0, 0, 1, 2, 3, 4, h1.SECONDS))
        self.check.side_effect = ["kernel", "checked"]
        packet, rows = h1.search(self.goal, self.worker, self.check, clock=lambda: next(times))
        self.assertIsNone(packet)
        self.assertEqual([r["reason"] for r in rows], ["kernel", "timeout"])
        self.assertEqual(self.check.call_args.args[1], h1.SECONDS - 4)

    def test_count_and_chain_bytes_are_both_bounded(self):
        self.check.return_value = "kernel"
        for size, limit in ((1, 3), (native.MAX_PACKET, 2)):
            self.worker.return_value = b"x" * size
            packet, rows = h1.search(self.goal, self.worker, self.check)
            self.assertIsNone(packet)
            self.assertEqual(len(rows), limit)

    def test_timeout_and_bad_packet_never_reach_checker(self):
        for result in (b"", b"x" * (native.MAX_PACKET + 1), subprocess.TimeoutExpired("worker", 1)):
            self.worker.side_effect = [result]
            self.assertIsNone(h1.search(self.goal, self.worker, self.check)[0])
        self.check.assert_not_called()

    def test_worker_cannot_supply_a_verdict(self):
        self.worker.return_value = {"reason": "checked"}
        with self.assertRaisesRegex(ValueError, "proof bytes"):
            h1.search(self.goal, self.worker, self.check)
        self.check.assert_not_called()


class Replay(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.work = Path(directory.name)
        self.goal = h1.Request("fixed")
        policy = patch.object(native, "model_policy", return_value="fixed")
        self.addCleanup(policy.stop)
        policy.start()

    def test_changed_goal_and_checker_are_rejected(self):
        isolated = Mock()
        for request in (h1.Request("other"), h1.Request("fixed", self.goal.roots[::-1])):
            with self.assertRaisesRegex(ValueError, "goal changed"):
                h1.replay_one(self.work, isolated, request, b"{}", 1)
        isolated.assert_not_called()

    def test_successful_exit_cannot_reuse_files(self):
        for name in ("checked.json", "inventory.json"):
            (self.work / name).write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "complete replay"):
            h1.replay_one(self.work, Mock(), self.goal, b"{}", 1)
        self.assertEqual((self.work / "inventory.json").read_bytes(), b"")

    def test_rejection_with_partial_output_is_a_hard_failure(self):
        def fake(entry, timeout):
            (self.work / "inventory.json").write_bytes(b"{}")
            raise subprocess.CalledProcessError(1, entry, output=b"error: Replay.credit: kernel rejected proof")

        with self.assertRaisesRegex(ValueError, "produced output"):
            h1.replay_one(self.work, fake, self.goal, b"{}", 1)

    def test_unknown_process_failure_is_not_a_proof_rejection(self):
        failed = Mock(side_effect=subprocess.CalledProcessError(1, "worker"))
        with self.assertRaises(subprocess.CalledProcessError):
            h1.replay_one(self.work, failed, self.goal, b"{}", 1)

    def test_h1_is_absent_from_public_consumers(self):
        self.assertFalse(any("h1" in name.lower() for name in native.CONSUMER_INPUTS))
        with self.assertRaisesRegex(ValueError, "missing H1"):
            h1.validate({})
