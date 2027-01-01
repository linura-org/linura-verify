"""Compilation can group cycles. Proof graphs cannot contain them."""

from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import import_components as components, incremental, invalidation, native  # noqa: E402


def batches(links):
    return components.batches({key: key.encode() for key in links}, links)


def paired(count):
    return {f"tools/a{i}.py": ("100644", f"import tools.a{i ^ 1}".encode()) for i in range(count)}


class ImportComponents(unittest.TestCase):
    def test_all_three_node_digraphs_match_independent_reachability(self):
        names = ("a", "b", "c")
        for mask in range(1 << 9):
            links = {a: tuple(b for j, b in enumerate(names) if mask & (1 << (3 * i + j)))
                     for i, a in enumerate(names)}
            graph, groups = batches(links)
            reach = {a: {a, *links[a]} for a in names}
            for k in names:
                for a in names:
                    if k in reach[a]:
                        reach[a].update(reach[k])
            owner = {a: min(b for b in reach[a] if a in reach[b]) for a in names}
            self.assertEqual(groups, {r: [a for a in names if owner[a] == r] for r in set(owner.values())})
            reverse = dict(reversed(list(links.items())))
            self.assertEqual(batches(reverse), (graph, groups))
            for root, group in groups.items():
                direct = {owner[p] for member in group for p in links[member]} - {root}
                self.assertEqual([p for _, p in graph[root].edges], sorted(direct))

    def test_deep_ring_and_independent_source_bound(self):
        size = components.MAX_SOURCES
        links = {str(i): (str((i + 1) % size),) for i in range(size)}
        graph, groups = batches(links)
        self.assertEqual(groups, {"0": sorted(links)})
        self.assertEqual(graph["0"].edges, ())
        with self.assertRaisesRegex(components.Limit, "source-count"):
            batches(dict(links, extra=()))
        links[str(size - 1)] = ()
        with self.assertRaisesRegex(components.Limit, "component-count"):
            batches(links)

    def test_exact_fact_and_premise_limits(self):
        links = {str(i): () for i in range(incremental.MAX_FACTS)}
        sources = tuple(links)[:incremental.MAX_PREMISES]
        links["255"] = sources
        self.assertEqual(len(batches(links)[0]), incremental.MAX_FACTS)
        with self.assertRaisesRegex(components.Limit, "component-count"):
            batches(dict(links, extra=()))
        links["255"] = sources + sources[:1]
        with self.assertRaisesRegex(components.Limit, "source-imports"):
            batches(links)
        links["255"] = ("254", *sources[:-1])
        links["254"] = ("255", sources[-1], "64")
        with self.assertRaisesRegex(components.Limit, "component-imports"):
            batches(links)
        with self.assertRaises(ValueError):
            incremental.dependencies({"a": incremental.Fact(b"x", (("cycle", "a"),))})

    def test_internal_order_multiplicity_and_invalid_inventory(self):
        links = dict(a=("b", "c", "b"), b=("a",), c=())
        original, _ = batches(links)
        for new in (("b", "b", "c"), ("b", "c")):
            graph, _ = batches(dict(links, a=new))
            self.assertNotEqual(graph["a"].value, original["a"].value)
            self.assertEqual(graph["a"].edges, original["a"].edges)
        for bad in ((), ("absent",), ("a", None), ["a"]):
            with self.assertRaises(ValueError):
                components.batches({"a": b""}, {"a": bad} if bad else {})

    def test_real_workers_above_old_file_limit_compare_every_artifact(self):
        # 129 two-file cycles plus a dependent outside the edited cycle.
        files = paired(258)
        files["tests/test_client.py"] = ("100644", b"from tools import a1")
        trial = incremental.Trial()
        first = invalidation.compare(trial, files, "runtime")
        self.assertEqual((first["sources"], first["components"], first["largest_component"]), (259, 130, 2))
        self.assertFalse(first["fallback"])
        self.assertIsNone(first["fallback_reason"])
        files["tools/a0.py"] = ("100644", b"import tools.a1\nraise RuntimeError('never execute')")
        edit = invalidation.compare(trial, files, "runtime")
        selected = ["tests/test_client.py", "tools/a0.py", "tools/a1.py"]
        self.assertEqual(edit["incremental"]["compiled"], selected)
        self.assertEqual(edit["clean"]["compiled"], sorted(files))
        self.assertEqual(edit["reused"], sorted(set(files) - set(selected)))
        # Break and restore an SCC, with a different old and new reverse index.
        previous = files["tools/a0.py"]
        files["tools/a0.py"] = ("100644", b"x=1")
        split = invalidation.compare(trial, files, "runtime")
        self.assertEqual(split["components"], 131)
        self.assertEqual(split["incremental"]["compiled"], selected)
        files["tools/a0.py"] = previous
        restored = invalidation.compare(trial, files, "runtime")
        self.assertEqual(restored["observation"], edit["observation"])
        self.assertEqual(restored["incremental"]["compiled"], selected)

    def test_unavailable_selector_has_no_reuse_across_generations(self):
        files = {"tools/a.py": ("100644", b"x=1")}
        trial = incremental.Trial()
        compare = invalidation.compare
        for reason, source in (("unresolved-import", {"tools/b.py": ("100644", b"import absent")}),
                               ("unsupported-layout", {"other/b.py": ("100644", b"x=1")}),
                               ("source-imports", {"tools/b.py": ("100644", b"import tools.a\n" * 65)})):
            compare(trial, files, "runtime")
            report = compare(trial, {**files, **source}, "runtime")
            self.assertTrue(report["fallback"])
            self.assertEqual(report["fallback_reason"], reason)
            self.assertIsNone(report["components"])
            self.assertIsNone(report["largest_component"])
            self.assertEqual(report["reused"], [])
            self.assertIsNone(trial.index)
            self.assertEqual(compare(trial, files, "runtime")["reused"], [])
        with patch.object(components, "batches", side_effect=ValueError):
            self.assertEqual(compare(trial, files, "runtime")["fallback_reason"], "selector-rejected")
        self.assertIsNone(trial.index)

    def test_diagnostic_driver_is_bound_outside_the_consumer(self):
        name = "tools/import_components.py"
        self.assertIn(name, invalidation.GLOBAL)
        self.assertNotIn(name, native.CONSUMER_INPUTS)
        files = {name: ("100644", b"x=0"), "tools/other.py": ("100644", b"x=2")}
        trial = incremental.Trial()
        invalidation.compare(trial, files, "runtime")
        files[name] = ("100644", b"x=1")
        self.assertEqual(invalidation.compare(trial, files, "runtime")["reused"], [])
