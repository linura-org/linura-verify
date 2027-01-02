"""H4 stale repairs, work selection, exact rejection and record controls."""

from copy import deepcopy
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import h3, h4, incremental  # noqa: E402
from tools.evidence import canonical  # noqa: E402


class Maintenance(unittest.TestCase):
    def setUp(self):
        self.packets = (b"authored", b"scripted")
        self.pins = tuple(map(h3.digest, self.packets))
        self.policy = h4.checker()

    @staticmethod
    def consume(root, packet, raw, hint):
        if root == "model":
            return h3.digest(packet)
        if b"left" in raw:
            raise incremental.Refusal(root, "BINDING")
        return h3.record(h3.parse(hint), raw)

    def simulate(self, consume):
        return h4.campaign(self.pins, self.policy, packets=self.packets, consume=consume)

    def test_selective_and_clean_calls_and_recovery(self):
        details, claims, controls = self.simulate(self.consume)
        h4.validate_trace(details, self.pins)
        self.assertEqual((len(claims), len(controls)), (11, 22))
        for claim in claims:
            for table, ranks in (("current", "after"), ("prior", "before")):
                self.assertEqual([row["key"] for row in claim[table]], [key for key, _ in claim[ranks]])
                depth = dict(claim[ranks])
                for row in claim[table]:
                    self.assertEqual(depth[row["key"]], max(
                        (depth[p] + 1 for _, p in row["imports"]), default=0))
        rows = {r["case"]: r for r in details["history"]}
        self.assertEqual(len(rows), 12)
        full = ["model", "repair"]
        for key in ("overflow", "replacement", "restored", "reinstated", "lost-index", "restart"):
            self.assertEqual(rows[key]["calls"], [full, full])
        for key in ("underflow", "repaired", "rename"):
            self.assertEqual(rows[key]["calls"], [["repair"], full])
        self.assertEqual(rows["unchanged"]["calls"], [[], full])
        self.assertEqual(rows["interrupted"]["calls"], [["model"]])
        self.assertEqual(rows["revoked"]["calls"], [])
        self.assertEqual(rows["revoked"]["refused"], full)
        self.assertEqual(rows["rename"]["refused"], ["repair"])
        self.assertNotEqual(rows["replacement"]["source"], rows["rename"]["source"])
        self.assertEqual(rows["repaired"]["observation"], rows["restart"]["observation"])
        self.assertNotEqual(rows["repaired"]["observation"], rows["replacement"]["observation"])

    def test_selection_missing_binding_or_proof_edge_fails(self):
        original = h4.graph

        def omit(*args):
            graph = original(*args)
            repair = graph["repair"]
            graph["repair"] = incremental.Fact(repair.value, tuple(e for e in repair.edges if e[0] != role))
            return graph

        for role in ("binding", "caller"):
            with self.subTest(role=role), patch.object(h4, "graph", omit), self.assertRaisesRegex(
                    ValueError, "disagreement|refusal outside|H4 replay changed"):
                self.simulate(self.consume)

    def test_both_paths_agreeing_on_wrong_reason_is_still_failure(self):
        def wrong(*args):
            value = self.consume(*args)
            return dict(value, reason="checked") if args[0] == "repair" else value
        with self.assertRaisesRegex(ValueError, "H4 replay changed for overflow"):
            self.simulate(wrong)

    def test_invalid_or_interchanged_packets_and_stale_trace(self):
        details, _, _ = self.simulate(self.consume)
        for pins in (self.pins[::-1], self.pins[:1], self.pins[:1] * 2, ("?", self.pins[1])):
            with self.subTest(pins=pins), self.assertRaises(ValueError):
                h4.campaign(pins, self.policy, packets=self.packets, consume=self.consume)
        for k in ("checker", "controls", "history"):
            with self.subTest(k=k), self.assertRaisesRegex(ValueError, "H4 scope"):
                h4.validate_trace(dict(details, **{k: None}), self.pins)
        for k in ("calls", "reused", "packet", "impact", "hint", "observation", "source", "refused"):
            changed = deepcopy(details)
            changed["history"][2][k] = None
            with self.subTest(k=k), self.assertRaisesRegex(ValueError, "H4 scope"):
                h4.validate_trace(changed, self.pins)

    def test_worker_failure_is_never_an_expected_interruption(self):
        def fail(*_):
            raise TimeoutError("deadline")
        with self.assertRaisesRegex(TimeoutError, "deadline"):
            self.simulate(fail)

    def test_kernel_rejection_needs_exact_challenge_and_empty_outputs(self):
        raw = h3.candidate(h3.ROOT, 1).replace(b"room", b"left")
        hint, proof = canonical([1, 0, 255]), self.packets[1]
        with TemporaryDirectory() as d:
            work = Path(d)
            files = {"hint.json": hint, "candidate.rs": raw, "proofs.json": proof,
                     "checked.json": b"", "inventory.json": b""}
            for path, data in files.items():
                (work / path).write_bytes(data)
            rejected = subprocess.CalledProcessError(1, ["lean"], output=b"error: kernel rejected proof")
            with self.assertRaises(incremental.Refusal):
                h4.reject_binding(rejected, work, raw, hint, proof)
            message = b"H3Replay.lean:6:0: error: kernel rejected proof"
            warning = (str(h4.ROOT / "tools/isolate.py").encode()
                       + b":75: DeprecationWarning: Due to '_pack_', the 'Rule' Structure will use MSVC layout.\n"
                       + b"  class Rule(c.Structure):\n")
            with self.assertRaises(incremental.Refusal):
                h4.reject_binding(subprocess.CalledProcessError(1, ["lean"], output=warning + message),
                                  work, raw, hint, proof)
            for status, output in ((-9, message), (-9, warning + message),
                                   (1, warning + b"error: unrelated\n" + message),
                                   (1, warning.replace(b"DeprecationWarning", b"Error") + message), (2, message), (1, message + b" for another theorem"),
                                   (1, message + b"\nerror: unrelated worker failure"),
                                   (1, message.replace(b"H3Replay", b"Other"))):
                failure = subprocess.CalledProcessError(status, ["lean"], output=output)
                with self.subTest(status=status, output=output), self.assertRaises(ValueError):
                    h4.reject_binding(failure, work, raw, hint, proof)
            for path, data in files.items():
                (work / path).write_bytes(data + b"x")
                with self.subTest(path=path), self.assertRaises(ValueError):
                    h4.reject_binding(rejected, work, raw, hint, proof)
                (work / path).write_bytes(data)
            with self.assertRaises(ValueError):
                h4.reject_binding(subprocess.CalledProcessError(1, ["lean"]), work, raw, hint, proof)


if __name__ == "__main__":
    unittest.main()
