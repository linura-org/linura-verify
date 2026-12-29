"""Compiler replay boundaries. The corresponding kernel checks run in make check."""

from copy import deepcopy
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from examples.check_design import credit, wrapping  # noqa: E402
from tools import f1  # noqa: E402


class Lowering(unittest.TestCase):
    def setUp(self):
        self.rows = [dict(entry=name, index=i, axioms=[]) for i, name in enumerate(("credit", "remaining"))]
        self.report = dict(entries=[dict(source=deepcopy(row), axioms=["propext"]) for row in self.rows],
                           wrappingAxioms=[], controls=[dict(target="F1." + name, rejection="kernel rejected proof",
                                                            axioms=[]) for name in ("wrapping", "hoisted")])

    def test_independent_outcomes(self):
        self.assertEqual((credit(254, 2), wrapping(254, 2)), (255, 0))
        self.assertEqual(f1.findings(self.report, self.rows),
                         dict(open="INCONCLUSIVE", rejected="INVALID", witness="REFUTED"))

    def test_exact_scope(self):
        for change in (lambda r: r["entries"].pop(), lambda r: r["entries"].reverse(),
                       lambda r: r["entries"][0]["source"].update(index=False),
                       lambda r: r["entries"][0].update(axioms=["sorryAx"]),
                       lambda r: r.update(wrappingAxioms=["new"]), lambda r: r["controls"].pop(),
                       lambda r: r["controls"][1].update(target="F1.wrapping"),
                       lambda r: r["controls"][0].update(rejection="timeout"),
                       lambda r: r["controls"][1].update(axioms=["new"])):
            report = deepcopy(self.report)
            change(report)
            with self.assertRaises(ValueError):
                f1.findings(report, self.rows)

    def test_wrapping_control_requires_the_source(self):
        self.report["entries"].pop(0)
        with self.assertRaisesRegex(ValueError, "missing F1 saturation proof"):
            f1.findings(self.report, self.rows[1:])

    def test_artifact_set(self):
        with TemporaryDirectory() as tmp:
            work = Path(tmp).resolve()
            path = work / "credit.f1"
            path.write_bytes(b"image")
            self.assertEqual(f1.images(work, ["credit"]), {"credit": b"image"})
            with self.assertRaises(ValueError):
                f1.images(work, ["credit", "remaining"])
            (work / "remaining.f1").symlink_to(path)
            for scope in (["credit"], ["credit", "remaining"]):
                with self.assertRaises(ValueError):
                    f1.images(work, scope)
