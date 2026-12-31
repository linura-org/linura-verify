"""Check the S4 withdrawal experiment independently of earlier replay outputs."""

import json
from pathlib import Path
import subprocess
import sys
import unittest
from dataclasses import replace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import f6, f6_use as use, native, object_relocation as obj, release_coverage, replay  # noqa: E402


class UseChecks(unittest.TestCase):
    def setUp(self):
        self.approved = use.Request("add", 0x4000, 255, 1)
        self.image = f6.lower(f6.leaf("add"))
        self.linked = obj.link(use.objects("add", self.image), entry="add", load_base=0x4000)
        self.args = dict(checker="a" * 64, inventory="b" * 64)
        scope = use.review(self.approved, **self.args)[0]
        self.checked = use.Observation(scope, 3, 10, 10, 13, 30)
        self.current = replace(self.checked, issued=11, now=11)

    def simulate(self, **changes):
        trial = dict(approved=self.approved, request=self.approved, checked=self.checked,
                     current=self.current, linked=self.linked, **self.args)
        return use.simulate(**(trial | changes))

    def test_exact_bytes_and_every_short_window(self):
        self.assertEqual(self.simulate(), (0, 1, 37))
        for available in (*range(30), None, True, 30.0, -1, obj.MAX_IMAGE_BYTES + 1):
            with self.subTest(available=available), patch.object(f6, "interpret") as action:
                self.assertIsNone(self.simulate(current=replace(self.current, available=available)))
                self.assertIsNone(self.simulate(checked=replace(self.checked, available=available)))
                action.assert_not_called()

    def test_invalid_missing_or_stale_either_end(self):
        for side in ("current", "checked"):
            self.assertIsNone(self.simulate(**{side: None}))
            for changes in (dict(epoch=0), dict(epoch=4), dict(epoch=True), dict(issued=12),
                            dict(now=13), dict(now=-1), dict(scope="1" * 64), dict(expires=13.0)):
                with self.subTest(side=side, changes=changes):
                    snapshot = self.current if side == "current" else self.checked
                    self.assertIsNone(self.simulate(**{side: replace(snapshot, **changes)}))

    def test_new_generation_requires_fresh_check_and_monotone_time(self):
        next_epoch = replace(self.current, epoch=4)
        self.assertIsNone(self.simulate(current=next_epoch))
        self.assertEqual(self.simulate(current=next_epoch, checked=next_epoch), (0, 1, 37))
        self.assertIsNone(self.simulate(current=replace(self.current, issued=9)))
        self.assertIsNone(self.simulate(checked=replace(self.checked, now=12)))
        self.assertIsNone(self.simulate(current=replace(self.current, now=13)))

    def test_same_result_does_not_transfer_a_check(self):
        self.assertIsNone(self.simulate(checker="c" * 64))
        self.assertIsNone(self.simulate(inventory="d" * 64))
        for fields in (dict(left=1, right=255), dict(action="execute"), dict(base=0x5000),
                       dict(entry="wrap")):
            self.assertIsNone(self.simulate(request=replace(self.approved, **fields)))
        swapped = replace(self.approved, left=1, right=255)
        self.assertIsNone(self.simulate(approved=swapped, request=swapped))

    def test_no_downgrade_or_ambiguous_request(self):
        for changes in (dict(entry="other"), dict(action="dispatch"), dict(right=True),
                        dict(left=256), dict(right=-1), dict(base=0), dict(base=0x4001),
                        dict(base=obj.MAX_LOAD), dict(base=16384.0)):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                bad = replace(self.approved, **changes)
                self.simulate(request=bad, approved=bad)

    def test_clobber_substitution_and_altered_vector_fail_before_use(self):
        fresh = obj.link(use.objects("add", f6.clobber(self.image)), entry="add", load_base=0x4000)
        bad = dict(self.linked, image=bytes(16) + self.image)
        for candidate in (fresh, bad, dict(self.linked, symbols={"add": 0x4000})):
            with patch.object(f6, "interpret") as action:
                with self.assertRaises(ValueError):
                    self.simulate(linked=candidate)
                action.assert_not_called()

    def test_history_keeps_working_after_withdrawal(self):
        before = use.history(self.approved, self.linked, **self.args)
        self.assertIsNone(self.simulate(current=None))
        self.assertEqual(before["address"], 0x4010)
        self.assertEqual(before, use.history(self.approved, self.linked, **self.args))
        self.assertFalse(any("f6_use" in path for path in native.CONSUMER_INPUTS))

    def test_all_profiles_rebuilt_without_prior_answers(self):
        cli = [sys.executable, "-I", "-B", str(ROOT / "tools/f6_use.py")]
        result = json.loads(subprocess.check_output(cli, timeout=30))
        self.assertIs(result["diagnostic_only"], True)
        rows = result["profiles"]
        self.assertEqual(set(rows), set(f6.ENTRIES))
        self.assertEqual(len({r["scope"] for r in rows.values()}), 3)
        for name, row in rows.items():
            self.assertEqual(row["pending"], release_coverage.inventory()[1])
            self.assertEqual(row["qualification"], "INCONCLUSIVE")
            self.assertEqual(row["current"], None if name == "sub" else row["stable"])
        self.assertEqual(rows["sub"]["stable"], [254, 0, 37])
        images = {k: f6.lower(f6.leaf(k)) for k in f6.ENTRIES}
        checker = replay.identity(f6.checker_inputs(ROOT))
        self.assertEqual(rows, json.loads(json.dumps(use.campaign(images, checker))))
        with self.assertRaises(ValueError):
            use.campaign({"sub": images["sub"]}, checker)
        images["wrap"] = f6.clobber(images["wrap"])
        with self.assertRaises(ValueError):
            use.campaign(images, checker)
