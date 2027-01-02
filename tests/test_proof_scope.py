"""J16 binder depth on every occurrence of a shared proof node."""

from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import proof_nodes as nodes, proof_scope as scope  # noqa: E402
from tools.evidence import canonical  # noqa: E402


TYPE = {"sort": {"level": 0}}


def variable(index):
    return {"bound": {"index": index}}


def analyze(term):
    edges, _ = nodes.graph(term)
    return scope.analyze(term, edges)


def closed():
    return [TYPE, variable(0), {"app": {"fn": 1, "arg": 1}}, {"lam": {"type": 0, "body": 2}}]


class Scoping(unittest.TestCase):
    def test_graph_coverage_alone_does_not_close_a_term(self):
        for binder in ("lam", "forallE"):
            term = [variable(0), {binder: {"type": 0, "body": 0}}]
            self.assertEqual(nodes.graph(term), ([[], [0, 0]], [1]))
            with self.assertRaisesRegex(ValueError, "open proof"):
                analyze(term)
        for tag in ("type", "value"):
            row = {"type": 0, "value": 0, "body": 1}
            row[tag] = 1
            with self.subTest(field=tag), self.assertRaisesRegex(ValueError, "open proof"):
                analyze([TYPE, variable(0), {"letE": row}])
        self.assertEqual(analyze([TYPE, variable(0), {"letE": {"type": 0, "value": 0, "body": 1}}])[0],
                         [0, 1, 0])

    def test_every_use_must_close_under_its_own_path(self):
        self.assertEqual(analyze(closed()), ([0, 1, 1, 0], [4, 1, 1, 1]))
        # Node 1 has a perfectly good first parent beneath the binder.
        for pair in ((3, 1), (1, 3)):
            term = closed() + [{"app": {"fn": pair[0], "arg": pair[1]}}]
            self.assertEqual(nodes.graph(term)[1][1], 2)
            with self.assertRaisesRegex(ValueError, "open proof"):
                analyze(term)
        # One route supplies two binders and another supplies only one.
        term = [TYPE, variable(1), {"lam": {"type": 0, "body": 1}},
                {"forallE": {"type": 0, "body": 2}}]
        self.assertEqual(analyze(term)[0], [0, 2, 1, 0])
        with self.assertRaisesRegex(ValueError, "open proof"):
            analyze(term + [{"app": {"fn": 2, "arg": 3}}])

    def test_projection_index_never_adds_scope(self):
        term = [TYPE, variable(0), {"proj": {"name": "P", "index": 99, "structureId": 1}},
                {"lam": {"type": 0, "body": 2}}]
        self.assertEqual(analyze(term)[0], [0, 1, 1, 0])
        term[1] = variable(1)
        with self.assertRaisesRegex(ValueError, "open proof"):
            analyze(term)

    def test_index_limit_and_ill_typed_fields(self):
        term = [TYPE, variable(510)] + [{"lam": {"type": 0, "body": k}} for k in range(1, 512)]
        self.assertEqual(analyze(term)[1], [513, 1, 511, 511])
        term[1] = variable(511)
        with self.assertRaisesRegex(ValueError, "open proof"):
            analyze(term)
        for bad in (512, -1, True, 0.0, "0"):
            term[1] = variable(bad)
            with self.subTest(index=bad), self.assertRaisesRegex(ValueError, "binder index"):
                analyze(term)

    def test_shared_graph_needs_no_tree_expansion(self):
        term = [TYPE, variable(0)]
        term += [{"app": {"fn": i, "arg": i}} for i in range(1, 510)]
        term.append({"lam": {"type": 0, "body": 510}})
        table, counts = analyze(term)
        self.assertEqual(table, [0] + [1]*510 + [0])
        self.assertEqual(counts, [512, 1, 1, 1])

    def test_recomputed_rows_cannot_replace_the_packet_inventory(self):
        terms = [closed(), [TYPE], closed()]
        data = canonical(dict(format="m0-proof-terms/1", terms=terms))
        graphs = nodes.project(data)
        base = nodes.measure(data, graphs)
        tables, roots = scope.project(terms, graphs)

        def validate(trial, counts):
            scope.validate({nodes.PHASE: base, scope.PHASE: scope.measure(base, trial, counts)})

        validate(tables, roots)
        for bounds, binders, maximum in ((1, 3, 1), (3, 1, 1), (0, 0, 0), (1, 2, 1)):
            changed = deepcopy(roots)
            changed[0][2:] = [bounds, binders, maximum]
            with self.subTest(counts=changed[0]), self.assertRaises(ValueError):
                validate(tables, changed)
        altered = deepcopy(tables)
        altered[0][2] = 0
        with self.assertRaisesRegex(ValueError, "scope disagrees"):
            validate(altered, roots)

    def test_binding_to_real_graph_rows_and_complete_counts(self):
        terms = [closed(), [TYPE], closed()]
        data = canonical(dict(format="m0-proof-terms/1", terms=terms))
        graphs = nodes.project(data)
        base = nodes.measure(data, graphs)
        tables, roots = scope.project(terms, graphs)
        details = scope.measure(base, tables, roots)
        rows = {nodes.PHASE: base, scope.PHASE: details}
        scope.validate(rows)
        for key in details:
            with self.subTest(field=key), self.assertRaises(ValueError):
                scope.validate(rows | {scope.PHASE: details | {key: None}})
        for broken in (None, [], [None] * 3, [[nodes.ROOTS[0], 4, "4"]] * 3):
            with self.subTest(graph=broken), self.assertRaises(ValueError):
                scope.validate(rows | {nodes.PHASE: base | {"roots": broken}})
        for key in ("packet", "binding"):
            with self.subTest(field=key), self.assertRaises(ValueError):
                scope.validate(rows | {nodes.PHASE: base | {key: "0"*64}})
        with self.assertRaises(ValueError):
            scope.validate(rows | {scope.PHASE: details | {"requirements": "0"*64}})
        for index, value in enumerate(("wrong", 3, 4, True, 2)):
            changed = deepcopy(roots)
            changed[0][index] = value
            with self.subTest(position=index), self.assertRaises(ValueError):
                scope.validate(rows | {scope.PHASE: scope.measure(base, tables, changed)})


if __name__ == "__main__":
    unittest.main()
