"""Model transport controls. The kernel checks the actual R0 trials during make check."""

from copy import deepcopy
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import impact, native  # noqa: E402
from tools.incremental import Fact  # noqa: E402


def use(name, role="use"):
    return Fact(b"output", ((role, name),))


class Impact(unittest.TestCase):
    def setUp(self):
        self.base = dict(a=Fact(b"one"), b=use("a"), c=use("b"), d=Fact(b"one"))
        self.roots = {"c", "d"}

    def claim(self, current, selected, revoked=()):
        return impact.claim(self.base, current, self.roots, revoked, selected)

    def test_exact_changed_input_and_dependent_order(self):
        self.assertEqual(self.claim(self.base, [])["order"], [])
        item = self.claim(dict(self.base, a=Fact(b"two")), ["c"])
        self.assertEqual(item["order"], [2, 1, 0])
        self.assertEqual(item["roots"], [2, 3])
        self.assertEqual(item["selected"], [2])
        self.assertEqual(item["prior"][0]["value"], item["prior"][3]["value"])
        self.assertNotEqual(item["current"][0]["value"], item["current"][3]["value"])

    def test_role_change_and_ordered_binding(self):
        current = dict(self.base, b=use("a", "new"))
        item = self.claim(current, ["c"])
        self.assertEqual(item["order"], [2, 1])
        self.assertNotEqual(item["prior"][1]["imports"], item["current"][1]["imports"])
        more = dict(self.base, b=Fact(b"output", (("first", "a"), ("second", "a"))))
        self.assertEqual(self.claim(more, ["c"])["current"][1]["imports"], [[0, 0], [1, 0]])

    def test_deletion_and_revocation_use_different_graphs(self):
        current = dict(self.base, b=use("d"))
        del current["a"]
        item = self.claim(current, ["c"])
        self.assertEqual(set(item["order"]), {0, 1, 2})
        self.assertEqual([row["key"] for row in item["current"]], [1, 2, 3])
        self.assertEqual(self.claim(current, ["c", "d"], {"d"})["order"], [2, 1, 3])
        self.assertEqual(self.claim(dict(self.base, b=use("d")), [], {"a"})["order"], [0])

    def test_exact_depth_for_each_small_acyclic_graph(self):
        # Exhaust every edge subset over the fixed key order. Compare
        # certificate levels against explicit path lengths in both revisions.
        edges = [(i, j) for i in range(5) for j in range(i)]
        prior = {}
        for mask in range(1 << len(edges)):
            graph = {str(i): Fact(b"same", tuple((str(j), str(j))
                     for bit, (src, j) in enumerate(edges) if i == src and mask & (1 << bit)))
                     for i in reversed(range(5))}
            item = impact.claim(prior, graph, {"4"}, (), [])
            for table, witness in ((prior, "before"), (graph, "after")):
                def lengths(key):
                    yield 0
                    for _, dep in table[key].edges:
                        for distance in lengths(dep):
                            yield distance+1

                self.assertEqual(item[witness], [[int(k), max(lengths(k))] for k in sorted(table)])
            prior = graph

    def test_ranks_are_local_to_each_generation_and_all_declarations(self):
        flip, chain, diamond = impact.depth_cases()
        self.assertEqual(flip["before"], [[0, 0], [1, 1]])
        self.assertEqual(flip["after"], [[0, 1], [1, 0]])
        self.assertEqual(flip["selected"], [0, 1])
        self.assertEqual(diamond["after"], [[0, 0], [1, 1], [2, 1], [3, 2]])
        self.assertEqual(chain["before"], chain["after"])
        self.assertEqual(sorted(n for _, n in chain["after"]), list(range(256)))
        self.assertEqual(chain["order"], [])
        self.assertEqual(chain["selected"], [])
        sparse = self.claim({k: v for k, v in self.base.items() if k != "a"} | {"b": use("d")}, ["c"])
        self.assertEqual(sparse["before"], [[0, 0], [1, 1], [2, 2], [3, 0]])
        self.assertEqual(sparse["after"], [[1, 1], [2, 2], [3, 0]])
        self.assertEqual(self.claim(self.base, ["c"], {"a"})["after"], sparse["before"])

    def test_old_domain_does_not_certify_an_unchanged_cycle(self):
        probes = list(impact.depth_controls())
        self.assertEqual(len({impact.digest(p) for p in probes}), 16)
        loop = probes[-1]
        self.assertEqual(loop["prior"], loop["current"])
        self.assertEqual(loop["current"][0]["imports"], [[0, 0]])
        self.assertEqual(loop["selected"], [])
        self.assertEqual(loop["order"], [])
        with self.assertRaises(ValueError):
            impact.claim({}, {"a": use("a")}, {"a"}, (), [])
        with self.assertRaises(ValueError):
            impact.claim({"a": use("a")}, {"a": Fact(b"a")}, {"a"}, (), ["a"])
        # A stale depth assignment changes the actual trace identity.
        item = self.claim(self.base, [])
        self.assertNotEqual(impact.digest(item), impact.digest(dict(item, after=item["after"][:-1])))

    def test_unsupported_graph_and_projection(self):
        for graph, selected in ((dict(self.base, b=use("c")), []), (dict(self.base, b=use("missing")), []),
                                (self.base, ["b"]), (self.base, ["d", "c"]), (self.base, ["d", "d"])):
            with self.assertRaises(ValueError):
                self.claim(graph, selected)
        with self.assertRaises(ValueError):
            self.claim(self.base, [], {"unknown"})

    def test_controls_preserve_original_claims(self):
        items = [self.claim(self.base, []), self.claim(dict(self.base, a=Fact(b"new")), ["c"])]
        saved = deepcopy(items)
        bad = list(impact.controls(items))
        self.assertEqual(len(bad), 5)
        self.assertEqual(bad[0]["selected"], [2])
        self.assertEqual(bad[1]["selected"], [])
        self.assertEqual(items, saved)

    def test_measurement_tracks_case_plan_and_driver(self):
        observations = {"q14." + case: dict(plans="a" * 64, impact=impact.digest(case)) for case in impact.CASES}
        links = {case: impact.digest(["a" * 64, impact.digest(case)]) for case in impact.CASES}
        self.assertEqual(len(links), 13)
        observations[impact.PHASE] = impact.scope(impact.sources(), links)
        impact.validate(observations)
        for key in ("plans", "impact"):
            with patch.dict(observations["q14.private"], {key: "b" * 64}), self.assertRaises(ValueError):
                impact.validate(observations)
        with patch.object(impact, "sources", return_value={"fake": b""}), self.assertRaises(ValueError):
            impact.validate(observations)
        del observations["q14.revoked"]
        with self.assertRaises(ValueError):
            impact.validate(observations)

    def test_domain_boundaries_keep_repeated_uses_and_generation_separation(self):
        full, denial = impact.boundaries()
        self.assertEqual(len(full["current"]), 256)
        self.assertEqual(full["current"][-1]["imports"], [[i, 0] for i in range(64)])
        self.assertEqual(full["selected"], [])
        self.assertEqual(denial["revoked"], [3])
        self.assertEqual(denial["roots"], [2, 3])
        self.assertEqual(denial["selected"], [3])
        self.assertNotEqual(denial["prior"][2], denial["current"][2])

    def test_transport_control_inventory_and_identity(self):
        bad = list(impact.malformed())
        self.assertEqual(len({impact.digest(row) for row in bad}), 14)
        links = {name: impact.digest(name) for name in impact.CASES}
        source = impact.sources()
        expected = impact.scope(source, links)
        self.assertEqual(expected["domain_controls"], len(bad))
        self.assertEqual(expected["controls"], 16)
        self.assertEqual(expected["boundary_cases"], 2)
        self.assertEqual(expected["depth_cases"], 3)
        self.assertEqual(expected["depth_controls"], 16)
        with patch.object(impact, "depth_controls", return_value=list(impact.depth_controls())[1:]):
            self.assertNotEqual(impact.scope(source, links)["depth_digest"], expected["depth_digest"])
        bad[-1]["order"].pop()
        with patch.object(impact, "malformed", return_value=bad):
            changed = impact.scope(source, links)
        self.assertNotEqual(expected["boundary_digest"], changed["boundary_digest"])

    def test_selector_only_output_and_unchecked_domains_are_refused(self):
        rows = {name: ("a"*64, self.claim(self.base, [])) for name in impact.CASES}
        good, bad, malformed = [True, True, True], [False, False, False], [True, False, False]
        expected = [good] * 13 + [bad] * 16 + [malformed] * 14 + [good] * 5 + [[True, True, False]] * 16

        def worker(compiler, source, work):
            def stage(module):
                (work / "Impact.lean").write_bytes((source / "Impact.lean").read_bytes())
                return "Impact.lean"
            return stage, None, None, lambda *args, **kwargs: impact.canonical(output)

        with TemporaryDirectory() as parent, patch.object(native, "lean_tools", side_effect=worker):
            output = expected
            impact.exercise(None, parent, rows)
            for output in ([True] * 13 + [False] * 16, [entry[:2] for entry in expected],
                           expected[:-1], expected[:29] + [good] * 14 + expected[43:],
                           expected[:29] + [bad] * 14 + expected[43:],
                           expected[:-16] + [good] * 16, expected[:-16] + [malformed] * 16):
                with self.assertRaisesRegex(ValueError, "disagrees"):
                    impact.exercise(None, parent, rows)

    def test_no_partial_output_or_success_on_negative_control(self):
        rows = {name: ("a"*64, self.claim(self.base, [])) for name in impact.CASES}
        with TemporaryDirectory() as parent:
            def worker(compiler, source, work):
                def stage(module):
                    (work / "Impact.lean").write_bytes((source / "Impact.lean").read_bytes())
                    return "Impact.lean"
                return stage, None, None, lambda *args, **kwargs: report

            for report in (b"", b"[]\n", impact.canonical([True] * 29)):
                with patch.object(native, "lean_tools", side_effect=worker), self.assertRaisesRegex(ValueError, "disagrees"):
                    impact.exercise(None, parent, rows)
            self.assertEqual(list(Path(parent).iterdir()), [])
            del rows["private"]
            with self.assertRaisesRegex(ValueError, "incomplete"):
                impact.exercise(None, parent, rows)
