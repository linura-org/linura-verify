"""Proof graph slot order, shared uses and measurement binding."""

from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import proof_nodes as nodes  # noqa: E402
from tools.evidence import canonical  # noqa: E402


def term():
    # Deliberately graph-only. The ordinary kernel separately checks typing.
    return [
        {"nat": {"value": 44}}, {"sort": {"level": 1}}, {"bound": {"index": 20}},
        {"const": {"levels": [0], "name": "True"}}, {"proj": {"index": 99, "name": "P", "structureId": 2}},
        {"app": {"fn": 3, "arg": 0}}, {"lam": {"type": 1, "body": 4}},
        {"forallE": {"type": 5, "body": 6}}, {"letE": {"type": 6, "value": 5, "body": 7}},
        {"app": {"fn": 8, "arg": 8}},
    ]


def packet():
    return canonical(dict(format="m0-proof-terms/1", terms=[term(), term(), term()]))


class ProofNodes(unittest.TestCase):
    def test_all_tags_use_operand_order_and_keep_repeated_uses(self):
        edges, parents = nodes.graph(term())
        self.assertEqual(edges, [[], [], [], [], [2], [3, 0], [1, 4], [5, 6], [6, 5, 7], [8, 8]])
        self.assertEqual(parents, [5, 6, 4, 5, 6, 7, 7, 8, 9])
        self.assertEqual(nodes.graph([term()[0]]), ([[]], []))
        changed = term()
        changed[-2]["letE"].update(type=5, value=6)
        other, same = nodes.graph(changed)
        self.assertEqual(same, parents)
        self.assertNotEqual(other, edges)

    def test_no_detached_component_or_forward_reference(self):
        for bad in ([], term() + term()[:1], term() + [{"app": {"fn": 6, "arg": 6}}],
                    [term()[0]] * 32769, [{"unsupported": {}}], [{"nat": {"value": 1}, "app": {}}]):
            with self.assertRaises(ValueError):
                nodes.graph(bad)
        for value in (True, 1.0, -1, 5, 6, 1000000):
            attempt = term()
            attempt[5]["app"]["arg"] = value
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "non-backward"):
                nodes.graph(attempt)
        for key in ("fn", "arg"):
            attempt = term()
            del attempt[5]["app"][key]
            with self.assertRaisesRegex(ValueError, "fields"):
                nodes.graph(attempt)

    def test_complete_ordered_packet(self):
        body = packet()
        rows = nodes.project(body)
        self.assertEqual([r[0] for r in rows], ["Replay.credit", "Replay.remaining", "Replay.refutation"])
        for bad in (b"", b" " * (nodes.native.MAX_PACKET + 1), body.replace(b"/1", b"/2"),
                    body.replace(b'"fn":3', b'"fn":1,"fn":3'), canonical(dict(format="m0-proof-terms/1", terms=[term()]))):
            with self.assertRaises(ValueError):
                nodes.project(bad)

    def test_cold_packet_and_measurement_are_both_required(self):
        data = packet()
        row = nodes.measure(data, nodes.project(data))
        rows = {nodes.PHASE: row, "m0.cold": {k: row[k] for k in ("packet", "proof_bytes")}}
        nodes.validate(rows)
        for phase, details in rows.items():
            with self.assertRaises(ValueError):
                nodes.validate({k: v for k, v in rows.items() if k != phase})
            for key in details:
                with self.subTest(key=key), self.assertRaises(ValueError):
                    nodes.validate(rows | {phase: details | {key: None}})
        for position, value in enumerate(("Replay.remaining", 1, 10)):
            changed = deepcopy(rows)
            changed[nodes.PHASE]["roots"][0][position] = value
            with self.assertRaises(ValueError):
                nodes.validate(changed)
        with self.assertRaises(ValueError):
            nodes.validate(rows | {nodes.PHASE: row | {"projection": "0" * 64}})


if __name__ == "__main__":
    unittest.main()
