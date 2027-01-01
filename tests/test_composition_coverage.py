"""Diagnostic A3 projections. Isolated kernel proofs remain mandatory in the full build."""

from copy import deepcopy
from dataclasses import replace
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import a2, a3, composition_coverage as system, native, proof_coverage as coverage, trust  # noqa: E402
from tools.evidence import canonical, reference  # noqa: E402


class Composed(unittest.TestCase):
    def setUp(self):
        sources, calls = a2.inventory(native.ROOT)
        image = b"F2/v1\nadjust strict v2\nload 2\nload 3\ntail 3\n"
        credit = native.read_unit(native.ROOT / "crates" / native.PACKAGE / "src" / "credit.rs")
        audit = dict(provider="strict", revision="v2", localAxioms=[], importAxioms=["propext"],
                     callers=[dict(entry=name, axioms=[]) for name in a2.CALLERS])
        source = dict(calls=audit, root="Replay.distance", creditAxioms=[], axioms=["propext"])
        target = dict(root="Replay.compiled", axioms=["propext"])
        challenge = dict(provider="strict", revision="v2", root="Replay.integration", localRoot="Replay.locals",
                         localAxioms=[], axioms=["propext"], witness=[2, 254, 0, 252, 0, 252])
        result = dict(source=source, target=target, integration=challenge)
        comparison = a3.integration(result, "strict", "v2", image, a3.reroute(image))[2]
        self.args = dict(checker="c" * 64, calls=calls, binding=("strict", "v2", sources["strict"], b"[1]"),
                         credit=(credit, b"[2]"), image=image, source=source,
                         target=dict(target, packet=trust.digest(b"[[1],[2]]"), image=reference("artifact", image)),
                         comparison=comparison)
        self.plan, self.rows = system.project(**self.args)

    def test_six_views_end_at_the_actual_image(self):
        report = system.report(self.plan, self.rows, self.args["comparison"])
        self.assertTrue(report["diagnostic_only"])
        positive = report["restored"]
        self.assertEqual(positive["diagnostic"], "ACCEPTED")
        self.assertEqual(report["incompatible"]["local_only"], "INCONCLUSIVE")
        self.assertEqual(report["incompatible"]["composed"], "REFUTED")
        self.assertEqual(report["incompatible"]["restored"], positive["context"]["artifact"])
        self.assertNotEqual(report["incompatible"]["changed"], positive["context"]["artifact"])
        self.assertEqual(tuple(positive["views"]), coverage.VIEWS)
        for label, view in positive["views"].items():
            self.assertEqual(view["gaps"], [])
            self.assertEqual({row["entry"] for row in view["expected"]}, set(system.ENTRIES))
            for i, use in enumerate(view["expected"]):
                for key in use["needs"]:
                    self.assertIn([label, i], positive["obligations"][key]["uses"])
        self.assertEqual(self.rows["routes"].axioms, ("propext",))
        self.assertEqual(self.rows["refinement"].axioms, ("propext",))
        self.assertEqual(self.rows["credit"].axioms, ())

    def test_missing_link_does_not_invalidate_local_results(self):
        for omitted in ("routes", "refinement", "image"):
            rows = {k: v for k, v in self.rows.items() if k != omitted}
            report = coverage.reconcile(self.plan, rows)
            self.assertEqual(report["diagnostic"], "INCONCLUSIVE")
            self.assertEqual({row["entry"] for row in report["views"]["behavior"]["gaps"]}, set(system.ENTRIES))
            for name in (*a2.CALLERS, "credit"):
                self.assertEqual(report["obligations"][name]["problems"], [])

    def test_no_exchanged_packet_image_or_counterexample(self):
        with self.assertRaisesRegex(ValueError, "challenge"):
            system.report(self.plan, self.rows, dict(self.args["comparison"], composed="ACCEPTED"))
        for patch in (dict(credit=(b"different", b"[2]")), dict(credit=(self.args["credit"][0], b"[3]")),
                      dict(image=a3.reroute(self.args["image"])),
                      dict(source=dict(self.args["source"], axioms=["sorryAx"])),
                      dict(target=dict(self.args["target"], image=self.args["comparison"]["changed"])),
                      dict(comparison=dict(self.args["comparison"], composed="ACCEPTED")),
                      dict(comparison=dict(self.args["comparison"], witness=[2, 254, 0, 252, 1, 252]))):
            with self.assertRaises(ValueError):
                system.project(**(self.args | patch))

    def test_new_checker_and_hypothesis_substitution(self):
        plan, _ = system.project(**(self.args | {"checker": "b" * 64}))
        self.assertEqual(coverage.reconcile(plan, self.rows)["diagnostic"], "INVALID")
        row = self.rows["F2/distance"]
        goal = replace(row.goal, hypotheses=(*row.goal.hypotheses, row.goal.conclusion), conclusion="True")
        altered = self.rows | {"F2/distance": replace(row, goal=goal)}
        self.assertEqual(coverage.reconcile(self.plan, altered)["diagnostic"], "INVALID")

    def test_all_measurement_bindings_share_only_per_provider_terms(self):
        checker = self.args["checker"]
        rows = {name: dict(checker=checker)
                for name in ("j.coverage.a2", "a3.replay", "a3.integration", "f2.lower", "f2.mutations")}
        rows["a3.replay"]["bindings"] = 4
        rows["a3.integration"]["controls"] = 3
        rows["f2.lower"]["entries"] = 6
        cases = {}
        for provider, revision in system.BINDINGS:
            cases[provider + "/" + revision] = {
                k: trust.digest(canonical([k, provider, revision if k != "packet" else None]))
                for k in ("scope", "report", "image", "packet")}
        rows[system.PHASE] = dict(checker=checker, entries=list(system.ENTRIES),
                                  views=list(coverage.VIEWS), reports=cases)
        rows["a3.replay"]["artifacts"] = {k: dict(image=r["image"], packet=r["packet"]) for k, r in cases.items()}
        system.validate(rows)
        for phase, field in (("a3.replay", "bindings"), ("a3.integration", "controls"), ("f2.lower", "entries")):
            for value in (0, None, float(rows[phase][field])):
                altered = deepcopy(rows)
                altered[phase][field] = value
                with self.subTest(phase=phase, value=value), self.assertRaisesRegex(ValueError, "coverage work"):
                    system.validate(altered)
        swapped = deepcopy(rows)
        artifacts = swapped["a3.replay"]["artifacts"]
        artifacts["strict/v1"], artifacts["strict/v2"] = artifacts["strict/v2"], artifacts["strict/v1"]
        with self.assertRaisesRegex(ValueError, "artifact"):
            system.validate(swapped)
        for key in rows:
            with self.assertRaises(ValueError):
                system.validate({k: v for k, v in rows.items() if k != key})
        for key in ("scope", "report", "image", "packet"):
            bad = deepcopy(rows)
            bad[system.PHASE]["reports"]["strict/v1"][key] = cases["remaining/v1"][key]
            with self.assertRaises(ValueError):
                system.validate(bad)
