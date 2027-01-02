"""J19 independent checker comparison and negative controls."""

from hashlib import sha256
from itertools import product
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import checker_independence as checker  # noqa: E402
from tools import evidence, trust_refinement as j15  # noqa: E402


def report(checker_id="1", **changes):
    value = dict(format=checker.FORMAT, checker=checker_id * 64, kernel="2" * 64,
                 statement="3" * 64, inputs="4" * 64, proof="5" * 64,
                 status="ACCEPTED", reasons=("checked",))
    return value | changes


class CheckerIndependenceTests(unittest.TestCase):
    def test_matching_reports_require_different_checker_identities(self):
        result = checker.compare(report(), report("6"))
        self.assertTrue(result["match"])
        self.assertTrue(result["independent"])
        self.assertTrue(result["diagnostic_only"])
        self.assertEqual(result["qualification"], "INCONCLUSIVE")

    def test_scope_and_result_drift_are_retained(self):
        result = checker.compare(report(), report("6", kernel="7" * 64,
                                                   statement="8" * 64, inputs="9" * 64,
                                                   proof="a" * 64, status="REFUTED",
                                                   reasons=("counterexample",)))
        self.assertFalse(result["match"])
        self.assertEqual({gap["field"] for gap in result["gaps"]},
                         {"kernel", "statement", "inputs", "proof", "status", "reasons"})

    def test_same_checker_is_not_independent(self):
        with self.assertRaisesRegex(checker.CheckerEvidenceError, "not independent"):
            checker.compare(report(), report())

    def test_malformed_reports_fail_closed(self):
        for bad in checker.controls().values():
            with self.assertRaises(checker.CheckerEvidenceError):
                checker.validate(bad)

    def test_unrecognized_reason_shape_is_rejected(self):
        for reasons in ([], ("",), ("x" * 129,), ("checked", "checked")):
            with self.assertRaises(checker.CheckerEvidenceError):
                checker.validate(report(reasons=tuple(reasons)))

    def test_exact_disagreements_and_snapshots(self):
        changes = dict(kernel="7"*64, statement="8"*64, inputs="9"*64, proof="a"*64,
                       status="REFUTED", reasons=("other",))
        for mask in range(1 << len(changes)):
            drift = {k: changes[k] for i, k in enumerate(changes) if mask & (1 << i)}
            a, b = report(), report("6", **drift)
            result = checker.compare(a, b)
            self.assertEqual(result["gaps"], [
                dict(field=k, first=a[k], second=b[k]) for k in drift])
            self.assertEqual(result["shared_kernel"], "kernel" not in drift)
            self.assertIs(result["match"], not drift)
            self.assertFalse(result["independence_verified"])
            self.assertEqual(result["independence_basis"], "distinct_reported_ids")
            a.clear()
            b.clear()
            self.assertEqual(result["first"], report())
            self.assertEqual(result["second"], report("6", **drift))

    def test_all_dispositions_and_reason_order(self):
        self.assertEqual(checker.STATUSES, set(j15.VERDICTS))
        for first, second in product(j15.VERDICTS, repeat=2):
            result = checker.compare(report(status=first), report("6", status=second))
            self.assertIs(result["match"], first == second)
            self.assertEqual(result["qualification"], "INCONCLUSIVE")
            self.assertTrue(result["diagnostic_only"])
        result = checker.compare(report(reasons=("a", "b")), report("6", reasons=("b", "a")))
        self.assertEqual(result["gaps"], [dict(field="reasons", first=("a", "b"), second=("b", "a"))])

    def test_strict_shapes_and_bounds_on_both_sides(self):
        class Alias(str):
            pass

        def reject(bad):
            for pair in ((bad, report("6")), (report("6"), bad)):
                with self.assertRaises(checker.CheckerEvidenceError):
                    checker.compare(*pair)

        for key in report():
            reject({k: v for k, v in report().items() if k != key})
            reject(report(**{key: []}))
        for key in ("checker", "kernel", "statement", "inputs", "proof"):
            for value in ("0"*64, "A"*64, "a"*63, "a"*65, "a"*64+"\n", Alias("a"*64)):
                reject(report(**{key: value}))
        for malformed in (None, [], report(extra="x"), report(format=Alias(checker.FORMAT)),
                          report(status=Alias("ACCEPTED")), {Alias(k): v for k, v in report().items()}):
            reject(malformed)
        limit = tuple(str(i).zfill(128) for i in range(checker.MAX_REASONS))
        self.assertEqual(checker.validate(report(reasons=limit))["reasons"], limit)
        for reasons in (limit + ("extra",), ["checked"], (" ",), ("checked ",), (" leading",),
                        ("NUL\x00",), ("line\n",), (True,), ([],), (Alias("checked"),)):
            reject(report(reasons=reasons))

    def test_checker_ids_bind_to_the_exact_consumer_source_bytes(self):
        sources = (b"checker-one", b"checker-two")
        ids = tuple(sha256(source).hexdigest() for source in sources)
        plan = j15.measurement(j15.sources())
        pins = dict(checkers=ids, checker_sources=sources, kernel="2"*64,
                    statement=evidence.canonical(plan["scope"]), inputs=evidence.canonical(j15.domain()),
                    proof=j15.certificate(plan["scope"], plan["table"]))
        identities = {key: sha256(pins[key]).hexdigest() for key in ("statement", "inputs", "proof")}
        a, b = (report(checker=digest, **identities) for digest in ids)
        self.assertTrue(checker.compare_pinned(a, b, **pins)["match"])
        with self.assertRaisesRegex(checker.CheckerEvidenceError, "source bytes"):
            checker.compare_pinned(a, b, **(pins | {"checker_sources": (b"checker-one", b"tampered")}))
        with self.assertRaisesRegex(checker.CheckerEvidenceError, "source bytes"):
            checker.compare_pinned(a, b, **(pins | {"checkers": ("1"*64, ids[1])}))

    def test_invalid_source_or_identity_never_reaches_comparison(self):
        class Alias(str):
            def __eq__(self, other):
                raise AssertionError("unvalidated checker identity compared")

        first, second = b"checker-one", b"checker-two"
        ids = tuple(sha256(source).hexdigest() for source in (first, second))
        pins = dict(checkers=ids, checker_sources=(first, second), kernel="2"*64,
                    statement=b"scope", inputs=b"cases", proof=b"certificate")
        with patch.object(checker, "compare", side_effect=AssertionError):
            for bad in (None, (), (first,), (first, second, first), [first, second],
                        (first, bytearray(second)), (first, b""), (bytes(evidence.MAX_OBJECT+1), second),
                        (second, first), (first, first)):
                with self.assertRaises(checker.CheckerEvidenceError):
                    checker.compare_pinned({}, {}, **(pins | {"checker_sources": bad}))
            for bad in ((Alias(ids[0]), ids[1]), (ids[0], Alias(ids[1])), ids[::-1], (ids[0], ids[0])):
                with self.assertRaises(checker.CheckerEvidenceError):
                    checker.compare_pinned({}, {}, **(pins | {"checkers": bad}))

    def test_common_staleness_and_checker_assignment_against_j15_bytes(self):
        # The reports are synthetic. Use both actual source files retained by J15.
        files = j15.sources()
        plan = j15.measurement(files)
        checker_sources = (files["tools/replay.py"], files["lean/DispositionReplay.lean"])
        pins = dict(checkers=tuple(sha256(source).hexdigest() for source in checker_sources),
                    checker_sources=checker_sources, kernel="2"*64,
                    statement=evidence.canonical(plan["scope"]), inputs=evidence.canonical(j15.domain()),
                    proof=j15.certificate(plan["scope"], plan["table"]))
        identities = {key: sha256(pins[key]).hexdigest() for key in ("statement", "inputs", "proof")}
        self.assertEqual(identities["proof"], plan["proof"])
        a, b = (report(checker=digest, **identities) for digest in pins["checkers"])
        result = checker.compare_pinned(a, b, **pins)
        self.assertTrue(result["match"])
        self.assertFalse(result["independence_verified"])
        self.assertEqual(result["qualification"], "INCONCLUSIVE")
        self.assertEqual(result["source_pins"], dict(zip(("first", "second"), pins["checkers"])))
        for index in (0, 1):
            changed = list(checker_sources)
            changed[index] += b" "
            with self.assertRaisesRegex(checker.CheckerEvidenceError, "source bytes"):
                checker.compare_pinned(a, b, **(pins | dict(checker_sources=tuple(changed))))
            updated = tuple(sha256(value).hexdigest() for value in changed)
            newer = checker.compare_pinned(a, b, **(pins | dict(checkers=updated, checker_sources=tuple(changed))))
            self.assertFalse(newer["match"])
            self.assertEqual(newer["gaps"], [])
            self.assertEqual(newer["pin_gaps"], [dict(side=("first", "second")[index], field="checker",
                                                      expected=updated[index], reported=pins["checkers"][index])])
        for key in ("statement", "inputs", "proof", "kernel"):
            changed = "b"*64 if key == "kernel" else pins[key] + b" "
            result = checker.compare_pinned(a, b, **(pins | {key: changed}))
            self.assertFalse(result["match"])
            self.assertEqual(result["gaps"], [])
            self.assertEqual([(g["side"], g["field"]) for g in result["pin_gaps"]],
                             [("first", key), ("second", key)])
        swapped = checker.compare_pinned(b, a, **pins)
        self.assertFalse(swapped["match"])
        self.assertEqual([g["field"] for g in swapped["pin_gaps"]], ["checker", "checker"])
        for values in (dict(checkers=()), dict(checkers=("1"*64,)*2), dict(checkers=("1"*64, [])),
                       dict(kernel="0"*64), dict(inputs=b""), dict(proof=bytearray(pins["proof"])),
                       dict(statement=bytes(evidence.MAX_OBJECT + 1))):
            with self.assertRaises(checker.CheckerEvidenceError):
                checker.compare_pinned(a, b, **(pins | values))


if __name__ == "__main__":
    unittest.main()
