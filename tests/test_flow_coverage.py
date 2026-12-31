"""A selected closure cannot silently replace the whole crate inventory."""

from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import flow_coverage as f  # noqa: E402


class FlowCoverage(unittest.TestCase):
    def setUp(self):
        self.files = f.a4.read_crate(f.native.ROOT / "profiles/a6")
        self.roots = ["linked", "guarded"]
        self.report = f.derive(self.files, self.roots)
        self.bodies = self.report["bodies"]

    def reject(self):
        with self.assertRaisesRegex(ValueError, "incomplete or redirected"):
            f.verify(self.files, self.roots, self.report)

    def test_inventory_and_selected_closure(self):
        self.assertEqual(self.report["reachable"]["linked"], ["advance", "clamp", "linked"])
        self.assertEqual(set(self.bodies), set(f.a6_checks.SPEC))
        self.assertEqual(self.report, f.verify(self.files, self.roots, self.report))
        del self.bodies["tick"]
        self.reject()

    def test_q02_required_root(self):
        self.report["roots"] = ["linked"]
        self.reject()
        with self.assertRaises(ValueError):
            f.verify(self.files, self.roots, f.derive(self.files, ["linked"]))

    def test_q06_unresolved_disconnected_call(self):
        data = self.files["lib.rs"] + b"\nfn other(x:u8)->u8 { missing(x) }"
        with self.assertRaises(f.r0.SourceError) as error:
            f.derive({"lib.rs": data}, self.roots)
        self.assertEqual(error.exception.kind, "UNSUPPORTED")
        self.assertEqual(error.exception.offset, data.index(b"missing"))

    def test_call_order_and_continuation(self):
        body = self.bodies["linked"]
        b = body["blocks"]
        self.assertEqual(body["entry"], "0.test")
        self.assertEqual(b["0"]["edges"], {"true": "0.value.0.0", "false": "1.0.0"})
        self.assertEqual(b["0.value.0"]["callee"], "advance")
        self.assertEqual(b["0.value.0"]["edges"], {"normal": "0.value.1", "fault": "fault"})
        self.assertEqual(b["0.value.1"]["edges"]["normal"], "0.value")
        self.assertEqual(b["0.value"]["callee"], "clamp")
        b["0.value.0"]["edges"]["normal"] = "return"
        self.reject()

    def test_zero_arguments_lazy_arms_and_binding(self):
        files = {"lib.rs": (b"fn zero()->u8{0u8} fn lazy(x:bool)->u8{"
                            b"let y:u8=zero(); if x { y } else { y - 1u8 }}")}
        report = f.derive(files, ["lazy"])
        self.assertEqual(report, f.verify(files, ["lazy"], report))
        b = report["bodies"]["lazy"]["blocks"]
        self.assertEqual(b["0"]["callee"], "zero")
        self.assertEqual(b["0"]["edges"]["normal"], "1.0")
        self.assertEqual(b["1"]["edges"], {"true": "1.1", "false": "1.2.0"})
        self.assertEqual(b["1.1"]["edges"], {"normal": "return"})
        self.assertEqual(b["1.2"]["edges"]["fault"], "fault")

    def test_fault_edges_and_changed_subject(self):
        blocks = self.bodies["guarded"]["blocks"]
        self.assertEqual(self.bodies["guarded"]["shape"], "IGGR")
        del blocks["0"]["edges"]["fault"]
        self.reject()
        changed = {"lib.rs": self.files["lib.rs"].replace(b"250u8", b"249u8")}
        self.assertEqual(f.derive(changed, self.roots)["bodies"], f.derive(self.files, self.roots)["bodies"])
        with self.assertRaises(ValueError):
            f.verify(changed, self.roots, f.derive(self.files, self.roots))

    def test_loop_exits_and_fault_states(self):
        f.controls(self.files)
        self.assertEqual(f.transfers()[2][-2:], "FE")
        self.assertEqual(f.transfers()[3][:2], "FE")
        self.report["loop"]["leave"] = "tick"
        self.reject()
        self.report["loop"] = dict(f.LOOP, back="return")
        self.reject()

    def test_exact_transcript(self):
        order = sorted(self.bodies)
        lines = [k + " " + self.bodies[k]["shape"] for k in order]
        expected = ("\n".join([*lines, "FEB", *f.transfers()]) + "\n").encode()
        f.compare(self.report, order, expected)
        for bad in (expected[:-1], expected.replace(b"FEB", b"FBB"), expected.replace(b"IGGR", b"IGR")):
            with self.assertRaises(ValueError):
                f.compare(self.report, order, bad)

    def test_bind_both_parent_measurements(self):
        full = f.derive(self.files, list(f.a6_checks.SPEC))
        details = f.measurement(full, "a" * 64, "b" * 64)
        observed = {f.PHASE: details, "a6.replay": {"subject": details["subject"]},
                    "a7.proofs": {"subject": details["loops"]}}
        f.validate(observed)
        for name in observed:
            with self.assertRaises(ValueError):
                f.validate({key: value for key, value in observed.items() if key != name})
        for key in details:
            changed = deepcopy(observed)
            changed[f.PHASE][key] = False
            with self.assertRaises(ValueError):
                f.validate(changed)
