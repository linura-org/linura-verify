"""Reject changed goals, misleading diagnostics and exhaustion in the H2 repair chain."""

from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import h1, h2, isolate, native, replay  # noqa: E402
from tools.evidence import canonical  # noqa: E402


class Consumer(unittest.TestCase):
    def test_only_canonical_byte_hints(self):
        for packet in (b"", b"[]\n", b"[1,0]\n", b"[1,-1]\n", b"[1,256]\n", b"[true,1]\n",
                       b"[1, 2]\n", b"[1,1,1]\n", b"[1,1]", b"[1,1.0]\n", b"0" * 11):
            with self.subTest(packet=packet), self.assertRaises(ValueError):
                h2.parse(packet)
        self.assertEqual(h2.parse(b"[255,255]\n"), [255, 255])

    def test_independent_obligation_check_over_changed_provider(self):
        for name, pair, expected in (
                ("original", [6, 6], ("checked", None)),
                ("revised", [6, 6], ("preservation", 0)),
                ("revised", [2, 6], ("descent", 2)),
                ("revised", [1, 1], ("preservation", 239)),
                ("revised", [2, 2], ("checked", None)),
                ("revised", [2, 1], ("checked", None))):
            report = dict(provider="H2." + name, hint=pair, failed=expected[1], axioms=["propext"])
            self.assertEqual(h2.audit(name, canonical(pair), report), expected)

    def test_old_provider_false_success_and_hidden_axiom(self):
        report = dict(provider="H2.revised", hint=[6, 6], failed=0, axioms=[])
        for change in (dict(provider="H2.original"), dict(hint=[2, 2]), dict(axioms=["Classical.choice"]),
                       dict(failed=None), dict(failed=False), dict(failed=2), dict(checked=True)):
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "disagreement"):
                h2.audit("revised", h2.SEED, dict(report, **change))

    def test_isolated_writes_and_no_public_replay_extension(self):
        self.assertEqual(isolate.OUTPUTS["H2Export.lean"], ("proofs.json",))
        self.assertEqual(isolate.OUTPUTS["H2Replay.lean"], ("checked.json", "inventory.json"))
        self.assertFalse(any("H2" in key for key in native.CONSUMER_INPUTS))
        self.assertNotIn("lean/H2Export.lean", h2.checker_inputs())


class Chain(unittest.TestCase):
    def setUp(self):
        self.goal = h2.request("fixed", "revised")
        self.propose = Mock(side_effect=[h2.SEED, canonical([2, 6]), canonical([2, 2])])
        self.check = Mock(side_effect=[("preservation", 0), ("descent", 2), ("checked", None)])
        self.offline = Mock(return_value="checked")

    def search(self, **kwargs):
        return h2.repair(self.goal, h2.SEED, self.propose, self.check, self.offline, **kwargs)

    def test_repairs_use_checked_witness_and_recheck_every_hint(self):
        packet, attempts, transitions = self.search()
        self.assertEqual(packet, canonical([2, 2]))
        self.assertEqual([call.args[0] for call in self.propose.call_args_list],
                         [h2.SEED, canonical([6, 6, 0, 2]), canonical([2, 6, 2, 4])])
        self.assertEqual([call.args[0] for call in self.check.call_args_list],
                         [h2.SEED, canonical([2, 6]), packet])
        self.assertEqual(self.offline.call_args.args[0], packet)
        h2.validate_trace(dict(attempts=attempts, transitions=transitions))

    def test_wrong_provider_and_missing_replay_stop_before_launch(self):
        with self.assertRaisesRegex(ValueError, "provider"):
            h2.repair(h2.request("fixed", "original"), h2.SEED, self.propose, self.check, self.offline)
        with self.assertRaisesRegex(ValueError, "offline"):
            h2.repair(self.goal, h2.SEED, self.propose, self.check, None)
        self.propose.assert_not_called()

    def test_deadline_includes_last_replay_even_if_it_returns_success(self):
        ticks = iter([*range(10), h1.SECONDS])
        packet, attempts, _ = self.search(clock=lambda: next(ticks))
        self.assertIsNone(packet)
        self.assertEqual(attempts[-1]["reason"], "timeout")
        self.assertEqual(self.offline.call_args.args[1], h1.SECONDS - 9)

    def test_timeout_on_rank_repair_never_restarts(self):
        self.check.side_effect = [("preservation", 0), subprocess.TimeoutExpired("replay", 1)]
        packet, attempts, _ = self.search()
        self.assertIsNone(packet)
        self.assertEqual([row["reason"] for row in attempts], ["preservation", "timeout"])
        self.assertEqual(self.propose.call_count, 2)
        self.offline.assert_not_called()

    def test_combined_byte_reservation_includes_failed_attempts(self):
        with patch.object(h1, "BYTE_LIMIT", native.MAX_PACKET + len(h2.SEED)):
            packet, attempts, _ = self.search()
        self.assertIsNone(packet)
        self.assertEqual(len(attempts), 2)
        self.assertEqual(self.propose.call_count, 2)
        self.offline.assert_not_called()

    def test_nonrepairable_failure_never_prompts_worker_again(self):
        self.check.side_effect = [("fault", 17)]
        with self.assertRaisesRegex(ValueError, "unknown check"):
            self.search()
        self.propose.assert_called_once()
        self.offline.assert_not_called()

    def test_replay_disagreement_is_fatal(self):
        self.offline.return_value = "descent"
        with self.assertRaisesRegex(ValueError, "disagreed"):
            self.search()
        self.offline.assert_called_once()

    def test_measurement_requires_chain_and_exact_replay(self):
        packet, attempts, transitions = self.search()
        checker = replay.identity(h2.checker_inputs())
        producer = sha256((native.ROOT / "lean/H2Export.lean").read_bytes()).hexdigest()
        rows = {"h2." + key: dict(checker=checker) for key in ("original", "controls", "repair", "offline")}
        rows["h2.original"].update(packet=sha256(h2.SEED).hexdigest())
        rows["h2.repair"].update(attempts=attempts, transitions=transitions, producer=producer)
        rows["h2.offline"].update(packet=sha256(packet).hexdigest())
        h2.validate(rows)
        for key in rows:
            with self.assertRaises(ValueError):
                h2.validate({k: v for k, v in rows.items() if k != key})
        for key, field, value in (("original", "packet", "old"), ("repair", "attempts", attempts[1:]),
                                  ("repair", "transitions", [[False, 2], [2, 4]]), ("repair", "producer", checker),
                                  ("offline", "packet", attempts[0]["packet"]), ("controls", "checker", "other")):
            changed = deepcopy(rows)
            changed["h2." + key][field] = value
            with self.subTest(key=key, field=field), self.assertRaises(ValueError):
                h2.validate(changed)
