"""Adversarial controls for the bounded trusted-step replacement experiment."""

from hashlib import sha256
import unittest

from tools import trust_refinement as refinement
from tools.evidence import canonical


def ident(value):
    return sha256(canonical(value)).hexdigest()


def inventory(*, changed=False, extra_premise=False):
    shared = ident("shared-definition")
    decode = ident("replacement-decoder" if changed else "decoder")
    premises = [{"name": "host", "identity": ident("linux-x86"), "depends": [],
                 "required": True}]
    if extra_premise:
        premises.append({"name": "new-host", "identity": ident("new-host"), "depends": [],
                         "required": True})
    return {
        "subject": ident("subject"),
        "checker": ident("checker-after" if changed else "checker-before"),
        "steps": [
            {"name": "shared", "identity": shared, "depends": [], "required": True},
            {"name": "decode", "identity": decode, "depends": ["shared"], "required": True},
        ],
        "premises": premises,
    }


def scope():
    return {"subject": "credit", "request": "R0", "target": "model",
            "inputs": ["0", "1", "2"]}


def certificate(before, after, *, verifier="independent-verifier", observations=None,
                domain=None):
    inputs = scope()["inputs"] if domain is None else domain
    observations = observations or [
        {"input": x, "before": int(x) + 1, "after": int(x) + 1} for x in inputs
    ]
    return {"format": refinement.FORMAT, "before": refinement.inventory_id(before),
            "after": refinement.inventory_id(after), "scope": refinement.scope_id(scope()),
            "verifier": ident(verifier), "domain": inputs, "observations": observations}


class RefinementTests(unittest.TestCase):
    def setUp(self):
        self.before = inventory()
        self.after = inventory(changed=True)
        self.outputs = {x: int(x) + 1 for x in scope()["inputs"]}

    def test_missing_refinement_withholds_acceptance(self):
        report = refinement.compare(self.before, self.after, scope(), self.outputs,
                                    self.outputs)
        self.assertEqual(report["disposition"], "INCONCLUSIVE")
        self.assertEqual(report["reasons"], ["MISSING_REFINEMENT"])
        self.assertFalse(refinement.can_authorize(report))

    def test_independent_bounded_equivalence_is_diagnostic(self):
        report = refinement.compare(
            self.before, self.after, scope(), self.outputs, self.outputs,
            certificate(self.before, self.after))
        self.assertEqual(report["disposition"], "ACCEPTED")
        self.assertEqual(report["reasons"], ["BOUNDED_EQUIVALENCE"])
        self.assertEqual(report["affected"], ["decode"])
        self.assertIn("shared", report["shared"])
        self.assertFalse(refinement.can_authorize(report))

    def test_changed_result_is_invalid_with_counterexample(self):
        after = dict(self.outputs)
        after["2"] = 99
        report = refinement.compare(
            self.before, self.after, scope(), self.outputs, after,
            certificate(self.before, self.after))
        self.assertEqual(report["disposition"], "INVALID")
        self.assertEqual(report["reasons"], ["RELATION_FALSE"])
        self.assertEqual(report["mismatches"][0]["input"], "2")

    def test_claimed_observation_cannot_hide_actual_difference(self):
        cert = certificate(self.before, self.after, observations=[
            {"input": "0", "before": 1, "after": 1},
            {"input": "1", "before": 2, "after": 2},
            {"input": "2", "before": 3, "after": 3},
        ])
        after = dict(self.outputs, **{"2": 7})
        report = refinement.compare(self.before, self.after, scope(), self.outputs, after, cert)
        self.assertEqual(report["disposition"], "INVALID")
        self.assertEqual(report["mismatches"][0]["input"], "2")

    def test_new_required_premise_invalidates_refinement(self):
        after = inventory(changed=True, extra_premise=True)
        report = refinement.compare(
            self.before, after, scope(), self.outputs, self.outputs,
            certificate(self.before, after))
        self.assertEqual(report["disposition"], "INVALID")
        self.assertEqual(report["reasons"], ["NEW_TRUST_PREMISE"])

    def test_scope_and_domain_are_bound(self):
        bad_scope = dict(scope(), target="other")
        with self.assertRaises(ValueError):
            refinement.compare(self.before, self.after, bad_scope,
                               self.outputs, self.outputs,
                               certificate(self.before, self.after))

    def test_inventory_cycles_and_missing_dependencies_rejected(self):
        bad = inventory()
        bad["steps"] = [{"name": "a", "identity": ident("a"), "depends": ["b"], "required": True},
                        {"name": "b", "identity": ident("b"), "depends": ["a"], "required": True}]
        with self.assertRaises(ValueError):
            refinement.validate_inventory(bad)
