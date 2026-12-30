"""A successful acquire and a successful current use need separate evidence."""

from collections import Counter
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import helper_lifetime as h, native  # noqa: E402


class Lifetime(unittest.TestCase):
    def test_release_keeps_order_and_breaks_use_for_both_contracts(self):
        for resource in ("view", "ticket"):
            baseline = h.inspect(resource, "exclusive", True, ())
            self.assertTrue(baseline["all_usable"])
            for suffix in ((), ("helper.add_other",), ("helper.add_other", "helper.release_other")):
                history = ("helper.release", *suffix)
                report = h.inspect(resource, "exclusive", True, history)
                self.assertEqual(report, dict(resource=resource, rely="exclusive", dominates=True,
                                              baseline="usable", selected="released", all_usable=False,
                                              index=0, release="helper.release"))

    def test_stable_environment_never_excuses_the_helper(self):
        for resource in ("view", "ticket"):
            for rely, expected in (("exclusive", "outside_rely"), ("stable", "outside_rely"), ("shared", "released")):
                report = h.inspect(resource, rely, True, ("outside.release",))
                self.assertEqual(report["selected"], expected)
                self.assertEqual("release" in report, rely == "shared")
                self.assertFalse(report["all_usable"])
            other = ("outside.add_other",)
            self.assertTrue(h.inspect(resource, "stable", True, other)["all_usable"])
            self.assertEqual(h.inspect(resource, "exclusive", True, other)["selected"], "outside_rely")
            violation = h.inspect(resource, "stable", True, (*other, "helper.release"))
            self.assertEqual((violation["release"], violation["index"]), ("helper.release", 1))

    def test_protect_exact_identity_and_observe_fifo_order(self):
        actions = ("helper.add_other", "outside.release_other")
        self.assertTrue(h.inspect("view", "stable", True, actions)["all_usable"])
        self.assertEqual(h.inspect("ticket", "stable", True, actions)["selected"], "impossible")
        two_adds = ("helper.add_other",) * 2
        self.assertTrue(h.inspect("view", "stable", True, two_adds)["all_usable"])
        self.assertEqual(h.inspect("ticket", "stable", True, two_adds)["selected"], "impossible")
        # A later serial never revives the retired sibling.
        self.assertEqual(h.inspect("view", "stable", True, actions * 2)["selected"], "impossible")

    def test_bypass_unavailable_and_refused_calls_are_separate(self):
        bypass = h.inspect("view", "shared", False, ())
        self.assertFalse(bypass["dominates"])
        self.assertEqual(bypass["selected"], "bypass")
        unavailable = h.inspect("unavailable", "shared", True, ())
        self.assertTrue(unavailable["dominates"])
        self.assertEqual(unavailable["baseline"], "unavailable")
        for resource in ("ticket", "view"):
            bad = h.inspect(resource, "shared", True, ("helper.release", "outside.release"))
            self.assertEqual(bad["selected"], "impossible")
            self.assertNotIn("release", bad)
            self.assertFalse(bad["all_usable"])

    def test_no_unknown_effect_or_unbounded_route(self):
        for case in (("cache", "stable", True, ()), ("ticket", "unknown", True, ()),
                     ("view", "exclusive", 1, ()), ("view", "shared", True, ("worker.release",)),
                     ("view", "shared", True, ("helper.release",) * 256)):
            with self.assertRaises(ValueError):
                h.inspect(*case)

    def test_all_rows_and_faults_are_observable(self):
        data, good, stale, masked, unbounded = h.corpus()
        counts = Counter()
        cases = list(h.cases())
        self.assertEqual(len(set(cases)), 9339)
        self.assertEqual(data, b"".join(h.request(*case) for case in cases))
        self.assertEqual({len(good), len(stale), len(masked), len(unbounded)}, {4 * len(cases)})
        for i, (resource, rely, enters, schedule) in enumerate(cases):
            span = slice(4*i, 4*i+4)
            ordered, baseline, selected, ok = good[span]
            self.assertEqual(ordered, enters)
            self.assertEqual(baseline, 3 if resource == "unavailable" else 0)
            self.assertEqual(ok, baseline == selected == 0)
            self.assertEqual(good[span] != stale[span], selected == 1)
            self.assertEqual(good[span] != unbounded[span], resource == "unavailable")
            if resource == "unavailable":
                self.assertEqual(good[span], bytes((1, 3, 3, 0)))
                self.assertEqual(unbounded[span], bytes((1, 0, 0, 1)))
                counts["zero_unbounded"] += 1
            if good[span] != masked[span]:
                self.assertNotEqual(rely, "exclusive")
                self.assertTrue(any(e.startswith("outside.") for e in schedule))
                counts["masked"] += 1
            if selected == 1:
                self.assertTrue(ordered)
                self.assertEqual(stale[span], bytes((1, 0, 0, 1)))
                counts["stale"] += 1
                trigger, = [e for e in schedule if e.endswith(".release")]
                counts[trigger.replace(".", "_")] += 1
            counts["cases"] += 1
            counts[h.OUTCOMES[selected]] += 1
        self.assertEqual(dict(counts), h.COUNTS)
        with patch.object(h, "cases", return_value=cases[1:]), self.assertRaises(ValueError):
            h.corpus()

    def test_control_context_and_inventory(self):
        source = h.sources()["calls.rs"]
        self.assertEqual(len({source, *h.controls(source)}), 4)
        for bad in (b"", source * 2):
            with self.assertRaises(ValueError):
                list(h.controls(bad))
        with TemporaryDirectory() as tmp, patch.object(native, "ROOT", Path(tmp)):
            for profile, files in (("lifetime", ("calls.rs",)), ("borrow", h.shared_views.RUST)):
                folder = Path(tmp) / "profiles" / profile
                folder.mkdir(parents=True)
                for name in files:
                    (folder / name).write_bytes(b"// fixture")
            self.assertEqual(set(h.sources()), {"calls.rs", "views.rs"})
            (folder / "extra.rs").touch()
            with self.assertRaises(ValueError):
                h.sources()
            (folder / "extra.rs").unlink()
            (folder / "views.rs").unlink()
            (folder / "views.rs").symlink_to(folder / "corpus.rs")
            with self.assertRaises(ValueError):
                h.sources()

    def test_measurements_share_scope_and_all_three_are_required(self):
        scope = dict(subject="b" * 64, corpus="c" * 64, expected="d" * 64, **h.COUNTS)
        observed = {name: scope for name in ("helper.model", "helper.rust", "helper.controls")}
        h.validate(observed)
        for name in observed:
            with self.assertRaises(ValueError):
                h.validate({k: v for k, v in observed.items() if k != name})
            for key in scope:
                with self.assertRaises(ValueError):
                    h.validate(observed | {name: scope | {key: False}})
        with self.assertRaises(ValueError):
            h.validate({k: scope | {"stale": 0} for k in observed})
        self.assertFalse(any("HelperLifetime" in name or "helper_lifetime" in name
                             or "lifetime/" in name for name in native.CONSUMER_INPUTS))
