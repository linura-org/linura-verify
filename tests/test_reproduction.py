"""Reproduction agreement is weaker than independent verification."""

from copy import deepcopy
import json
import subprocess
import sys
import unittest
from unittest.mock import patch

from test_source_decision import SourceFixture
from tools import evidence, native, reproduction, reproduction_checks, trust, verification


class Reproduction(SourceFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.packet = b"packet"
        self.first = self.checked()
        self.pins = dict(expect_plan=verification._plan_id(self.plans), expect_packet=trust.digest(self.packet),
                         host_receipts=(b"host-a preparation", b"host-b preparation"))

    def checked(self):
        return dict(operation="replay", format=verification.FORMAT, plans=self.plans,
                    evaluations=self.complete(self.plans, self.packet, self.report))

    def compare(self, second, **pins):
        return reproduction.compare(self.first, second, self.packet, **(self.pins | pins))

    def test_complete_comparison_is_always_diagnostic(self):
        with patch.object(native, "check", side_effect=AssertionError):
            result = self.compare(deepcopy(self.first))
        self.assertEqual(result["gaps"], [])
        self.assertEqual(result["qualification"], "INCONCLUSIVE")
        self.assertTrue(result["diagnostic_only"])
        self.assertEqual(set(result["first"]["entries"]), set(native.ENTRIES))
        self.assertNotIn("tools/reproduction.py", native.CONSUMER_INPUTS)
        data = evidence.canonical(self.first)
        reproduction_checks.exercise(data, data, self.packet, dict(plan=self.pins["expect_plan"],
                                                                  packet=self.pins["expect_packet"],
                                                                  host_receipts=self.pins["host_receipts"]))

    def test_matching_unexpected_plans_and_wrong_packet(self):
        result = self.compare(self.first, expect_plan="1"*64)
        self.assertEqual(result["gaps"], [dict(field="plan", side=s) for s in ("first", "second")])
        for pins in (dict(expect_packet="2"*64), dict(expect_plan=None), dict(expect_packet=True)):
            with self.assertRaises(ValueError):
                self.compare(self.first, **pins)
        with self.assertRaises(ValueError):
            reproduction.compare(self.first, self.first, b"other", **(self.pins | dict(expect_packet=trust.digest(b"other"))))
        for receipts in ((b"same", b"same"), (b"one",), (b"", b"two")):
            with self.assertRaises(ValueError):
                self.compare(self.first, host_receipts=receipts)

    def test_two_internally_consistent_checker_revisions(self):
        with patch.object(self, "checker", "3"*64), patch.object(self, "plans", None):
            self.plans = self.plan()
            changed = self.checked()
        result = self.compare(changed)
        self.assertIn(dict(field="plan", side="second"), result["gaps"])
        for entry in native.ENTRIES:
            for field in ("statements", "audit", "decision", "bundle"):
                self.assertIn(dict(entry=entry, field=field), result["gaps"])

    def test_plan_only_or_incomplete_snapshot(self):
        second = deepcopy(self.first)
        second["evaluations"].pop(native.ENTRIES[-1])
        for invalid in (second, dict(operation="plan", format=verification.FORMAT, plans=self.plans)):
            with self.assertRaises(ValueError):
                self.compare(invalid)

    def test_command_validates_files_pins_and_exit_status(self):
        files = [self.root / name for name in ("left", "right", "packet", "host-a", "host-b")]
        for path in files[:2]:
            path.write_bytes(evidence.canonical(self.first))
        files[2].write_bytes(self.packet)
        files[3].write_bytes(self.pins["host_receipts"][0])
        files[4].write_bytes(self.pins["host_receipts"][1])
        def run(*extra):
            return subprocess.run([sys.executable, "-I", "-B", native.ROOT / "tools/reproduction.py",
                                   *files[:3], "--expect-plan", self.pins["expect_plan"], "--expect-packet",
                                   self.pins["expect_packet"], "--host-receipt", files[3], "--host-receipt", files[4], *extra], capture_output=True, timeout=15)
        good = run()
        self.assertEqual(good.returncode, 5, good.stderr)
        self.assertEqual(json.loads(good.stdout), self.compare(self.first))
        self.assertEqual(run("--expect-plan", self.pins["expect_plan"]).returncode, 2)
        for data in (b"{}", b"x"*(native.MAX_PACKET+1)):
            files[-1].write_bytes(data)
            bad = run()
            self.assertEqual((bad.returncode, bad.stdout), (2, b""))
