"""Dependency and differential replay checks. make check also runs the real kernels."""

import sys
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import q14  # noqa: E402
from tools.incremental import Fact, Refusal, Trial, closure, dependencies  # noqa: E402


def caller(parent):
    return Fact(b"same goal", (("import", parent),))


class ReplayTests(unittest.TestCase):
    roots = frozenset(("a", "b", "c"))

    def setUp(self):
        self.graph = dict(shared=Fact(b"shared"), private=Fact(b"x"), middle=caller("shared"),
                          a=caller("middle"), b=caller("middle"), c=caller("private"))
        self.trial = Trial()
        self.calls = []
        self.compare()

    def evaluate(self, selected, rows):
        self.calls.append((set(selected), set(rows)))
        for key in selected:
            rows[key] = key.encode()
        return rows, b"complete"

    def compare(self, **kwargs):
        return self.trial.compare(self.graph, self.roots, self.evaluate, **kwargs)

    def test_actual_work_and_cold_oracle(self):
        self.graph["private"] = Fact(b"changed")
        self.assertEqual(self.compare()["rechecked"], ["c"])
        self.assertEqual(self.calls[-2:], [({"c"}, {"a", "b"}), (self.roots, set())])
        self.graph["shared"] = Fact(b"new")
        self.assertEqual(self.compare()["rechecked"], ["a", "b"])
        self.assertEqual(self.compare()["reused"], ["a", "b", "c"])

    def test_redirect_removal_and_typed_edge(self):
        self.graph["middle"] = caller("private")
        del self.graph["shared"]
        self.assertEqual(self.compare()["rechecked"], ["a", "b"])
        self.graph["middle"] = Fact(b"same goal", (("another role", "private"),))
        self.assertEqual(self.compare()["rechecked"], ["a", "b"])
        self.graph["private"] = Fact(b"new")
        self.assertEqual(self.compare()["rechecked"], ["a", "b", "c"])

    def test_rebuild_on_loss_or_corruption(self):
        for index in (None, {}, {"shared": set()}):
            self.trial.index = index
            self.assertEqual(self.compare()["reused"], [])
        self.trial.index["shared"].clear()
        self.graph["shared"] = Fact(b"different")
        self.assertEqual(self.compare()["reused"], [])

    def test_revocation_precedes_any_import_and_discards_prior_generation(self):
        for _ in range(2):
            result = self.compare(revoked={"shared"})
            self.assertEqual(result, dict(rechecked=[], reused=[], refused=["a", "b"], reason="REVOKED"))
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(self.compare()["reused"], [])

    def test_dangling_or_cyclic_graph_never_uses_previous(self):
        for middle in (caller("absent"), caller("a"), caller("middle"),
                       Fact(b"x", (("x", "shared"), ("x", "private")))):
            with self.assertRaises(ValueError):
                self.trial.compare(dict(self.graph, middle=middle), self.roots, self.evaluate)
            self.assertEqual(self.compare()["reused"], [])

    def test_budget_and_changed_root_set(self):
        with self.assertRaises(ValueError):
            dependencies({str(n): Fact(b"x") for n in range(257)})
        with self.assertRaises(ValueError):
            self.trial.compare(self.graph, {"unknown"}, self.evaluate)
        self.assertEqual(self.trial.compare(self.graph, {"a"}, self.evaluate)["reused"], [])
        self.assertEqual(self.compare()["reused"], [])

    def test_interruption_and_partial_results_are_never_published(self):
        for phase in ("selective", "clean"):
            def interrupt(selected, rows):
                if bool(rows) == (phase == "selective"):
                    rows["a"] = b"incomplete"
                    raise TimeoutError
                return self.evaluate(selected, rows)

            with self.assertRaises(TimeoutError):
                self.trial.compare(self.graph, self.roots, interrupt)
            self.assertEqual(self.compare()["reused"], [])
        with self.assertRaisesRegex(ValueError, "incomplete"):
            self.trial.compare(self.graph, self.roots, lambda *_: ({}, b"partial"))
        self.assertEqual(self.compare()["reused"], [])

    def test_disagreement_disables_reuse_and_keeps_both_observations(self):
        for failure in ("root", "decision", "refusal"):
            trial = Trial()
            trial.compare(self.graph, self.roots, self.evaluate)

            def disagree(selected, rows):
                if not rows:
                    return self.evaluate(selected, rows)
                if failure == "refusal":
                    raise Refusal("a", "unexpected")
                if failure == "root":
                    rows["a"] = b"wrong"
                return rows, b"changed" if failure == "decision" else b"complete"

            with self.assertRaisesRegex(ValueError, "disagreement"):
                trial.compare(self.graph, self.roots, disagree)
            self.assertNotEqual(*trial.disagreement)
            with self.assertRaisesRegex(ValueError, "disabled"):
                trial.compare(self.graph, self.roots, self.evaluate)

    def test_refusal_is_scoped_and_cannot_seed_reuse(self):
        def refuse(selected, rows):
            raise Refusal("c", "failed clause")

        self.graph["private"] = Fact(b"false requirement")
        trace = self.trial.compare(self.graph, self.roots, refuse)
        self.assertEqual(trace, dict(rechecked=["c"], reused=["a", "b"], refused=["c"], reason="failed clause"))
        self.assertEqual(self.compare()["reused"], [])

    def test_profile_binds_packet_policy_context_and_entry(self):
        inputs = {"M0": b"policy", "build": b"flags", "source-cases.json": b"original"}
        plans = {entry: dict(request=dict(semantics="subject", contract="formula", source=entry),
                             statements={"F": {"cases": [[1, 0, 1]]}}) for entry in ("credit", "remaining")}

        def run(context=inputs, packet=b"proof"):
            return self.trial.compare(q14.premises(context, packet, plans), q14.ROOTS, self.evaluate)

        run()
        for change in ("M0", "build"):
            self.assertEqual(run(dict(inputs, **{change: b"revised"}))["reused"], ["M0"] if change == "build" else [])
            run()
        self.assertEqual(run(packet=b"other proof")["reused"], [])
        run()
        plans["credit"]["request"]["source"] = "other"
        self.assertEqual(run()["rechecked"], ["credit"])
        plans["remaining"]["statements"]["F"]["cases"][0][2] = 0
        self.assertEqual(run()["rechecked"], ["remaining"])

    def test_reverse_closure_matches_independent_forward_scan(self):
        # Exhaust every ordered four-node DAG and every single-edge toggle.
        edges = [(str(a), str(b)) for a in range(4) for b in range(a)]

        def graph(mask):
            return {str(n): Fact(b"x", tuple((b, b) for i, (a, b) in enumerate(edges)
                                             if mask & (1 << i) and a == str(n))) for n in range(4)}

        for mask in range(1 << len(edges)):
            old = graph(mask)
            for i, (changed, _) in enumerate(edges):
                new = graph(mask ^ (1 << i))
                expected = {changed}
                for key in old:
                    if any(p in expected for fact in (old[key], new[key]) for _, p in fact.edges):
                        expected.add(key)
                self.assertEqual(closure({changed}, dependencies(old)[1], dependencies(new)[1]), expected)
