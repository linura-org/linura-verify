"""F7 load-use revalidation and withdrawal controls."""

from itertools import product
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import f6_use, load_eligibility as eligibility, object_relocation as obj  # noqa: E402


def record(**changes):
    value = dict(format=eligibility.FORMAT, image="1" * 64, manifest="2" * 64,
                 entry="entry", load_base=0x1000, target="3" * 64, runtime="4" * 64,
                 toolchain="5" * 40, policy_epoch="6" * 64, source="7" * 64, revoked=False)
    return value | changes


class LoadEligibilityTests(unittest.TestCase):
    def test_unchanged_inputs_are_eligible_only_for_diagnostic_use(self):
        report = eligibility.revalidate(record(), record())
        self.assertTrue(report["eligible"])
        self.assertTrue(report["diagnostic_only"])
        self.assertEqual(report["qualification"], "INCONCLUSIVE")

    def test_image_and_manifest_changes_withhold_use(self):
        report = eligibility.revalidate(record(), record(image="8" * 64, manifest="9" * 64))
        self.assertFalse(report["eligible"])
        self.assertEqual({gap["field"] for gap in report["gaps"]}, {"image", "manifest"})

    def test_runtime_inputs_and_revocation_are_rechecked(self):
        report = eligibility.revalidate(record(), record(runtime="8" * 64, policy_epoch="9" * 64,
                                                         revoked=True, target="a" * 64))
        self.assertFalse(report["eligible"])
        self.assertEqual({gap["field"] for gap in report["gaps"]},
                         {"runtime", "policy_epoch", "target", "revoked"})

    def test_entry_base_toolchain_and_source_changes_are_visible(self):
        report = eligibility.revalidate(record(), record(entry="other", load_base=0x2000,
                                                         toolchain="8" * 40, source="9" * 64))
        self.assertFalse(report["eligible"])
        self.assertEqual({gap["field"] for gap in report["gaps"]},
                         {"entry", "load_base", "toolchain", "source"})

    def test_every_combination_of_drift_and_revocation(self):
        changes = dict(image="8"*64, manifest="9"*64, entry="other", load_base=0x2000, target="a"*64,
                       runtime="b"*64, toolchain="c"*40, policy_epoch="d"*64, source="e"*64)
        for mask in range(1 << len(changes)):
            drift = {k: changes[k] for i, k in enumerate(changes) if mask & (1 << i)}
            for old, new in product((False, True), repeat=2):
                first, second = record(revoked=old), record(revoked=new, **drift)
                report = eligibility.revalidate(first, second)
                fields = [*drift, *(["revoked"] if old or new else [])]
                self.assertEqual(report["gaps"], [
                    {"field": key, "retained": first[key], "current": second[key]} for key in fields])
                self.assertIs(report["eligible"], not fields)
                self.assertTrue(report["diagnostic_only"])
                self.assertEqual(report["qualification"], "INCONCLUSIVE")

    def test_real_inert_reconstruction_requires_consumer_pins(self):
        request = f6_use.Request("add", 0x4000, 255, 1)
        _, code, pins = f6_use.review(request, "a"*64, "b"*64)
        objects = f6_use.objects(request.entry, code)
        linked = obj.link(objects, entry=request.entry, load_base=request.base)
        context = {k: record()[k] for k in ("target", "runtime", "toolchain", "policy_epoch", "source", "revoked")}
        first = eligibility.observe(linked, context=context, **pins)
        self.assertEqual(first, record(image=linked["image_sha256"], manifest=pins["expected_manifest_root"],
                                       entry="add", load_base=0x4000))
        second = eligibility.observe(linked, context=context | {"revoked": True}, **pins)
        self.assertFalse(eligibility.revalidate(first, second)["eligible"])
        for bad in (linked | {"image": bytes(len(linked["image"]))}, linked | {"entry": "other"},
                    obj.link(objects, entry="add", load_base=0x5000)):
            with self.assertRaises(ValueError):
                eligibility.observe(bad, context=context, **pins)
        for key in pins:
            bad = "c"*64 if key == "expected_manifest_root" else ("c"*64,)*2
            with self.assertRaises(ValueError):
                eligibility.observe(linked, context=context, **(pins | {key: bad}))
        for invalid in (context | {"image": "d"*64}, {}, context | {"revoked": 0}):
            with self.assertRaises(eligibility.EligibilityError):
                eligibility.observe(linked, context=invalid, **pins)

    def test_bounds_strict_types_and_exact_fields_on_both_sides(self):
        upper = obj.MAX_LOAD - obj.LOAD_ALIGNMENT
        for base in (obj.MIN_LOAD, upper):
            self.assertTrue(eligibility.validate(record(load_base=base, entry="z"*128)))
        def rejects(value):
            for pair in ((value, record()), (record(), value)):
                with self.assertRaises(eligibility.EligibilityError):
                    eligibility.revalidate(*pair)

        for key in record():
            rejects({k: v for k, v in record().items() if k != key})
            rejects(record(**{key: []}))
        for bad in (None, [], record(unexpected=True), record(format="v2"), record(revoked=0)):
            rejects(bad)
        for bad in (True, 0, 4096.0, -4096, upper + 1, obj.MAX_LOAD, 1 << 1500):
            rejects(record(load_base=bad))
        for bad in ("", " ", " padded", "trailing ", "entry\0", "line\n", "z"*129):
            rejects(record(entry=bad))
        for key in ("image", "manifest", "target", "runtime", "policy_epoch", "source", "toolchain"):
            width = 40 if key == "toolchain" else 64
            for bad in ("0"*width, "A"*width, "g"*width, "a"*(width-1), "a"*(width+1), "a"*width+"\n"):
                rejects(record(**{key: bad}))

    def test_malformed_records_fail_closed(self):
        for bad in eligibility.controls().values():
            with self.assertRaises(eligibility.EligibilityError):
                eligibility.validate(bad)


if __name__ == "__main__":
    unittest.main()
