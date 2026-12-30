"""A wider claim requires complete, ordered evidence for one exact implementation."""

from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import f3, i6, i7  # noqa: E402
from tools.evidence import canonical  # noqa: E402


class Domains(unittest.TestCase):
    def setUp(self):
        self.files, self.image, self.cases = i7.fixture()

    def test_irregular_intervals_and_nonzero_start(self):
        case = dict(self.cases[0], input=[3, 40], intervals=[[3, 3], [4, 35], [36, 40]])
        _, scope = i7.prepare("1" * 64, self.files, self.image, [case])
        self.assertEqual((scope["goals"], scope["intervals"], scope["points"]), (1, 3, 38))
        row = dict(contract=i7.contract(case["input"], case["result"]), semantics="pure-scalar/v1",
                   assumptions={}, open=[], discharged=[], exclusions=["native"], axioms=["propext"])
        self.assertEqual(i6.unsupported(row), "domain_limit")

    def test_gaps_duplicates_overlap_reordering_and_caps(self):
        single = dict(self.cases[0], input=[0, 3])
        for spans in ([], [[0, 1], [3, 3]], [[0, 1], [1, 3]], [[2, 3], [0, 1]], [[0, 3], [0, 3]],
                      [[0, 2]], [[0, 4]], [[1, 3]], [[0, 1], [2, 1], [2, 3]], [[False, 3]]):
            with self.subTest(spans=spans), self.assertRaises(ValueError):
                i7.validate_case(dict(single, intervals=spans))
        for change in (dict(input=[0, 32], intervals=[[0, 32]]), dict(result=[3, 2]), dict(result=[0, 256]),
                       dict(input=[0, 16], intervals=[[i, i] for i in range(17)])):
            with self.subTest(change=change), self.assertRaises(ValueError):
                i7.validate_case(dict(single, **change))
        for batch in ([], self.cases * 2, self.cases[:1] * 2):
            with self.assertRaises(ValueError):
                i7.prepare("1" * 64, self.files, self.image, batch)

    def test_key_covers_scope_and_layout(self):
        def key(files=self.files, image=self.image, checker="1" * 64, **changes):
            packet, _ = i7.prepare(checker, files, image, [dict(self.cases[0], **changes)])
            return packet["queries"][0]["key"]

        layout = [[0, 0], [1, 31], *self.cases[0]["intervals"][1:]]
        keys = [key(), key(checker="2" * 64), key(files={"lib.rs": self.files["lib.rs"] + b"\n"}),
                key(image=self.image.replace(b"[3]", b"[2]", 1)), key(intervals=layout),
                key(result=[0, 31]), key(entry="inc")]
        self.assertEqual(len(set(keys)), len(keys))

    def test_signature_is_checked_on_both_sides(self):
        with self.assertRaisesRegex(ValueError, "unary byte"):
            i7.prepare("1" * 64, {"lib.rs": b"pub fn limit(x:i8)->i8{x}"},
                       f3.HEADER + canonical([["limit", [3, 3], [[1, 0], [12]]]]), self.cases[:1])
        with self.assertRaisesRegex(ValueError, "changed F3"):
            i7.prepare("1" * 64, self.files, self.image.replace(b"[2,2]", b"[3,3]", 1), self.cases)


class Results(unittest.TestCase):
    def setUp(self):
        packet, self.scope = i7.prepare("a" * 64, *i7.fixture())
        self.queries = packet["queries"][1:2]
        q, = self.queries
        violation = [[32], [0, 32]]
        parts = [[span, None] for span in q["intervals"]]
        parts[1][1] = violation
        self.row = dict(key=q["key"], axioms=["propext"], parts=parts, witness=violation)
        result, = i7.audit(self.queries, [self.row])
        self.assertEqual(result["witness"], dict(inputs=["32"], reason="result", value="32"))

    def test_partition_and_aggregate_must_agree(self):
        parts = self.row["parts"]
        for change in (dict(key="0" * 64), dict(axioms=["sorryAx"]), dict(parts=parts[:-1]),
                       dict(parts=parts[::-1]), dict(witness=None), dict(witness=[[33], [0, 33]]),
                       dict(parts=[[[False, 31], None], *parts[1:]])):
            with self.subTest(change=change), self.assertRaises(ValueError):
                i7.audit(self.queries, [dict(self.row, **change)])
        for rows in ([], [self.row] * 2):
            with self.assertRaises(ValueError):
                i7.audit(self.queries, rows)

    def test_wrong_local_witness_even_after_a_violation(self):
        for index, bad in ((1, [[32], [0, 31]]), (1, [[32], [0, 256]]), (1, [[64], [0, 32]]),
                           (2, [[32], [1]]), (7, [[255], [True]])):
            row = deepcopy(self.row)
            row["parts"][index][1] = bad
            if index == 1:
                row["witness"] = bad
            with self.subTest(index=index, bad=bad), self.assertRaises(ValueError):
                i7.audit(self.queries, [row])

    def test_measurement_scope(self):
        rows = {name: self.scope for name in i7.PHASES}
        i7.validate(rows)
        with self.assertRaises(ValueError):
            i7.validate({"i7.replay": self.scope})
        for key in self.scope:
            changed = dict(self.scope, **{key: "0" * 64 if type(self.scope[key]) is str else 1})
            with self.subTest(field=key), self.assertRaises(ValueError):
                i7.validate(dict(rows, **{"i7.controls": changed}))
        with self.assertRaisesRegex(ValueError, "incomplete I7"):
            i7.validate({k: dict(v, points=1023) for k, v in rows.items()})


if __name__ == "__main__":
    unittest.main()
