"""Selector, adapter and measurement tests. make check runs the real A4 workers."""

from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import a4, benchmark, graph_checks as fixture, graph_replay as graph, incremental, native  # noqa: E402
from tools.evidence import canonical  # noqa: E402


def worker(packet, rejection):
    """Use a distinguishable stand-in for every complete table, including local slots."""
    rows = []
    for i, (table, supplied) in enumerate(json.loads(packet)):
        image = "\n".join((a4.PROFILE, *(row[0] for row in table), "", graph.digest(canonical(table))))
        if supplied is not None and image != supplied:
            if i != rejection:
                raise ValueError("unexpected rejection")
            return None
        rows.append(dict(image=list(image.encode("ascii")), audit=dict(entries=len(table), axioms=[])))
    return rows


class GraphChecks(unittest.TestCase):
    def setUp(self):
        self.files = a4.read_crate(ROOT / "profiles/relay")
        self.trial = incremental.Trial()
        self.run = Mock(side_effect=worker)
        self.roots = fixture.ROOTS

    def compare(self, files=None, context=b"checked", **kwargs):
        return graph.compare(self.trial, "test", self.files if files is None else files,
                             self.roots, context, self.run, **kwargs)

    def test_independent_edits_and_replay_work(self):
        seed, images, _ = self.compare()
        for label in fixture.EDITS:
            with self.subTest(label=label):
                self.run.reset_mock()
                trace, actual, cost = self.compare(fixture.edit(self.files, label))
                self.assertEqual(self.run.call_count, 2)
                for call, selected in zip(self.run.call_args_list, [fixture.WORK[label], self.roots], strict=True):
                    self.assertEqual([table[-1][0] for table, _ in json.loads(call.args[0])], list(selected))
                    self.assertIsNone(call.args[1])
                self.assertEqual(trace["rechecked"], sorted(fixture.WORK[label]))
                self.assertEqual({k for k in images if images[k] != actual[k]}, set(fixture.WORK[label]))
                self.assertNotEqual(trace["observation"], seed["observation"])
                self.assertEqual(cost["selective_total"], cost["invalidation"] + cost["selective"])
                self.assertEqual(cost["regression"], cost["selective_total"] > cost["full"])
                restored = self.compare()[0]
                self.assertEqual(restored["observation"], seed["observation"])
                self.assertEqual(restored["rechecked"], trace["rechecked"])
                self.assertEqual(restored["reused"], trace["reused"])

    def test_removed_import_is_absent_and_later_edit_does_not_invalidate(self):
        removed = fixture.edit(self.files, "remove")
        _, before, _ = self.compare(removed)
        self.assertNotIn(b"correction::identity", before["charge::net"])
        self.run.reset_mock()
        trace, images, _ = self.compare(fixture.edit(removed, "private"))
        self.run.assert_called_once()
        self.assertEqual(trace["rechecked"], [])
        self.assertEqual(before, images)

    def test_reindexed_arbitrary_closure_keeps_repeated_calls_and_argument_slots(self):
        data = (b"pub fn alpha(a:u8,b:u8)->u8 { a } pub fn beta(a:u8,b:u8)->u8 { b } "
                b"pub fn f(a:u8,b:u8)->u8 { beta(beta(b,a), b) }")
        plan = a4.extract({"lib.rs": data}, ["alpha", "f"])
        table = graph.projection(plan, "f")
        self.assertEqual([row[0] for row in table], ["beta", "f"])
        self.assertEqual(table[1][1], [[0, 1, 0], [0, 2, 1]])
        self.roots = ("f", "alpha")
        trace, images, _ = self.compare({"lib.rs": data})
        self.assertEqual(trace["rechecked"], ["alpha", "f"])
        self.assertEqual(set(images), {"alpha", "f"})

    def test_context_module_and_root_order_are_part_of_the_observation(self):
        a = self.compare()[0]
        b = self.compare(context=b"other checker")[0]
        revised = self.files | {"lib.rs": self.files["lib.rs"] + b"\n"}
        c = self.compare(revised, context=b"other checker")[0]
        self.roots = self.roots[::-1]
        d = self.compare(revised, context=b"other checker")[0]
        self.assertEqual(len({case["observation"] for case in (a, b, c, d)}), 4)
        for case in (a, b, c, d):
            self.assertEqual(case["reused"], [])

    def test_matching_negative_has_no_images_or_reusable_index(self):
        _, old, _ = self.compare()
        removed = fixture.edit(self.files, "remove")
        good, images, _ = self.compare(removed)
        root = self.roots[0]
        bad, outputs, _ = self.compare(removed, images={root: old[root]}, reject=root)
        self.assertEqual(bad["reason"], "KERNEL_REJECTED_IMAGE")
        self.assertEqual(bad["refused"], [root])
        self.assertEqual(outputs, {})
        self.assertIsNone(self.trial.index)
        repair, rebuilt, _ = self.compare(removed)
        self.assertEqual(good["observation"], repair["observation"])
        self.assertEqual(repair["reused"], [])
        self.assertEqual(images, rebuilt)
        with self.assertRaisesRegex(ValueError, "unexpected successful"):
            self.compare(removed, images={root: images[root]}, reject=root)

    def test_invalid_images_scope_and_missing_module_stop_before_worker(self):
        self.compare()
        self.run.reset_mock()
        for files, values in ((self.files, dict(images={"absent": b"stale"})),
                              (self.files, dict(images={self.roots[0]: b""})),
                              (self.files, dict(reject=self.roots[0])),
                              ({k: v for k, v in self.files.items() if k != "common.rs"}, {})):
            with self.assertRaises(ValueError):
                self.compare(files, **values)
            self.assertIsNone(self.trial.index)
        self.run.assert_not_called()
        self.assertEqual(self.compare()[0]["reused"], [])

    def test_bad_output_has_no_fallback_to_previous_root(self):
        for mutation in ("partial", "swapped", "count", "axiom", "boolean", "timeout"):
            with self.subTest(mutation=mutation):
                self.run.side_effect = worker
                self.compare()

                def altered(packet, rejection):
                    rows = worker(packet, rejection)
                    if mutation == "partial":
                        return rows[:1]
                    if mutation == "swapped":
                        return rows[::-1]
                    if mutation == "count":
                        rows[0]["audit"]["entries"] = True
                    elif mutation == "axiom":
                        rows[0]["audit"]["axioms"] = ["Classical.choice"]
                    elif mutation == "boolean":
                        rows[0]["image"][-1] = True
                    else:
                        raise subprocess.TimeoutExpired("worker", 1)
                    return rows

                self.run.side_effect = altered
                with self.assertRaises((ValueError, subprocess.TimeoutExpired)):
                    self.compare()
                self.assertIsNone(self.trial.index)

    def test_reused_row_disagreement_is_preserved_and_disables_trial(self):
        self.compare()

        def different(packet, rejection):
            rows = worker(packet, rejection)
            rows[0]["audit"]["axioms"] = ["propext"]
            return rows

        self.run.side_effect = different
        with self.assertRaisesRegex(ValueError, "disagreement"):
            self.compare()
        self.assertTrue(self.trial.disabled)
        self.assertNotEqual(*self.trial.disagreement)
        with self.assertRaisesRegex(ValueError, "disabled"):
            self.compare()

    def test_rejection_classification_is_bound_to_attempted_index(self):
        with patch.object(graph.a1, "replay_packet") as replay:
            check = graph.worker("work", "isolated")
            check(b"payload", 2)
            replay.assert_called_once_with("work", "isolated", "GraphReplay.lean",
                                           b"payload", "graph table 2: kernel rejected proof")

    def test_benchmark_rejects_missing_work_wrong_scope_and_changed_results(self):
        def run():
            context = fixture.scope("1" * 64)
            with benchmark.phase("graph", context=graph.digest(context), checker="1" * 64):
                fixture.scenarios(self.files, context, worker, lambda _: None)

        samples = []
        with redirect_stdout(StringIO()):
            benchmark.sample(run, {}, samples.append)
        rows = {r["phase"]: r["details"] for r in samples[0]["measurements"]}
        fixture.validate(rows)
        self.assertEqual(rows["graph.stale.full"]["attempted"], ["charge::net"])
        self.assertEqual(rows["graph.detached.selective"]["workers"], 0)
        for label, change in (
                ("graph.repair", None), ("graph.seed_private.selective", dict(observation="a" * 64)),
                ("graph.shared.selective", dict(subject="b" * 64)), ("graph.private.invalidation", dict(edges=0)),
                ("graph.fallback.selective", dict(selected=[])), ("graph.remove.full", dict(submitted=True)),
                ("graph.stale.full", dict(attempted=list(self.roots))), ("graph.stale.selective", dict(decision={})),
                ("graph.detached.selective", dict(packet_bytes=1))):
            with self.subTest(label=label):
                changed = deepcopy(rows)
                if change is None:
                    del changed[label]
                else:
                    changed[label].update(change)
                with self.assertRaisesRegex(ValueError, "graph|kernel"):
                    fixture.validate(changed)

    def test_development_modules_do_not_enter_replay(self):
        self.assertTrue({"tools/graph_replay.py", "tools/graph_checks.py", "lean/GraphReplay.lean",
                         "lean/A4Check.lean"}.isdisjoint(native.CONSUMER_INPUTS))
