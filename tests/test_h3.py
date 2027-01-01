"""H3 contract, feedback, replay and counterexample attribution controls."""

from copy import deepcopy
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import h1, h3, isolate  # noqa: E402
from tools.evidence import canonical  # noqa: E402


class Repair(unittest.TestCase):
    def setUp(self):
        self.goal = h1.Request("fixed")
        self.propose = Mock(side_effect=[canonical([i, 0, 255]) for i in h3.ORDER])
        self.rows = [h3.record(i, h3.candidate(h3.ROOT, i)) for i in h3.ORDER]
        self.consume = Mock(side_effect=self.rows)
        self.confirm = Mock(return_value="checked")

    def test_exact_domain_and_closed_guard_family(self):
        for proposal in (b"[2,1,255]\n", b"[1,0,254]\n", b"[true,0,255]\n", b"[1.0,0,255]\n",
                         b"[1, 0,255]\n", b"[1,0,255]", b"[1,0,255,1]\n", b"[3,0,255]\n",
                         b"fn fake() {}", None):
            with self.subTest(proposal=proposal), self.assertRaises(ValueError):
                h3.parse(proposal)
        self.assertEqual(h3.candidate(h3.ROOT, 1), (h3.ROOT / h3.CREDIT).read_bytes())
        self.assertEqual(len({r["source"] for r in self.rows}), 3)
        self.assertEqual(isolate.OUTPUTS["H3Export.lean"], ("proofs.json",))
        self.assertEqual(isolate.OUTPUTS["H3Replay.lean"], ("checked.json", "inventory.json"))

    def test_historical_subject_domain_and_chain_are_pinned(self):
        attempts, trace = h3.search(self.goal, self.propose, self.consume, self.confirm)
        self.assertEqual([c.args[0] for c in self.propose.call_args_list], [b"[]\n", b"[0]\n", b"[0,255]\n"])
        self.assertEqual(self.confirm.call_args.args[0], b"[1,0,255]\n")
        details = dict(checker=h3.checker(), packet="A", attempts=attempts, trace=trace, rust=[0, 3],
                       producer=h3.digest((h3.ROOT / "lean/H3Export.lean").read_bytes()),
                       offline=deepcopy(trace[-1]))
        observed = {h3.PHASE: details, "m0.cold": {"packet": "A"}}
        h3.validate(observed)
        for key, value in (("checker", "bad"), ("producer", "bad"), ("packet", "B"),
                           ("rust", [0]), ("offline", trace[0]), ("attempts", attempts[1:]),
                           ("trace", trace[::-1])):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "repair scope"):
                h3.validate(dict(observed, **{h3.PHASE: dict(details, **{key: value})}))
        for key, value in (("source", trace[-1]["source"]), ("inputs", [True, 0]), ("axioms", []),
                           ("reason", "checked")):
            changed = deepcopy(details)
            changed["trace"][0][key] = value
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "repair scope"):
                h3.validate_trace(changed, "A")

    def test_timeouts_and_offline_disagreement_do_not_close_a_goal(self):
        for confirm in (None, Mock(return_value="overflow"), Mock(side_effect=TimeoutError)):
            with self.subTest(confirm=confirm), self.assertRaises(ValueError):
                h3.search(self.goal, self.propose, self.consume, confirm)
            self.propose.reset_mock()
            self.propose.side_effect = [canonical([i, 0, 255]) for i in h3.ORDER]
            self.consume.side_effect = self.rows

    def test_rejection_must_be_specific_and_leave_no_evidence(self):
        with TemporaryDirectory() as tmp:
            work = Path(tmp)
            for reason in (None, b"worker error", b"error: changed H3 domain"):
                def isolated(_):
                    if reason is not None:
                        if b"domain" in reason:
                            (work / "checked.json").write_bytes(b"partial")
                        raise subprocess.CalledProcessError(1, ["lean"], output=reason)
                with self.subTest(reason=reason), self.assertRaises(ValueError):
                    h3.reject_narrowing(work, isolated, b"source")

    def test_stale_checker_output_and_producer_forgery(self):
        data = canonical([2, 0, 255])
        raw = h3.candidate(h3.ROOT, 2)
        with TemporaryDirectory() as tmp:
            work = Path(tmp)
            run = Mock()
            with self.assertRaisesRegex(ValueError, "changed H3 request"):
                h3.verify(work, run, {Path(__file__): b"stale"}, data, raw, 1)
            run.assert_not_called()
            for payload in (b"[]", b'{"code":2,"reason":"checked"}', b'{"source":"fake"}'):
                def isolated(_, timeout):
                    (work / "checked.json").write_bytes(data)
                    (work / "inventory.json").write_bytes(payload)
                with self.subTest(payload=payload), self.assertRaisesRegex(ValueError, "replay disagreement"):
                    h3.verify(work, isolated, {}, data, raw, 1)


if __name__ == "__main__":
    unittest.main()
