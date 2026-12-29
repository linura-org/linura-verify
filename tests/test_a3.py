"""Check composition scope and reverse dependencies separately from Lean replay."""

from copy import deepcopy
from graphlib import CycleError
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import a2, a3, incremental, native, r0  # noqa: E402


class Composition(unittest.TestCase):
    def setUp(self):
        self.source, self.top = a3.inventory(native.ROOT)
        _, self.calls = a2.inventory(native.ROOT)

    def graph(self, **options):
        args = dict(checker="checker", calls=self.calls, top=self.top, credit=(b"add", b"sum"),
                    provider="remaining", source=b"subtract", proof=b"difference", revision="v1")
        return a3.dependencies(**dict(args, **options))

    def test_binds_every_argument_and_call_span(self):
        steps = [expr for _, expr in self.top["bindings"]] + [self.top["result"]]
        self.assertEqual([self.source[start:end] for _, start, end, *_ in steps],
                         [b"available", b"shortfall", b"credit"])
        self.assertEqual([use[3] for use in self.top["uses"]], [0, 1, 0, 1, 2, 3])
        for parser in (r0.Parser, a2.CallParser):
            with self.assertRaises(ValueError):
                parser(self.source).unit("distance")

    def test_local_success_does_not_authorize_another_graph(self):
        for old, new in ((b"above, below", b"above, above"), (b"above, below", b"below, above"),
                         (b"available(x, y)", b"available(y, x)"), (b"shortfall", b"available"),
                         (b"available", b"distance"), (b"available(x, y)", b"available(x, below)"),
                         (b"credit", b"adjust"), (b"above: u8", b"x: u8")):
            with self.subTest(change=new), self.assertRaises(ValueError):
                a3.SystemParser(self.source.replace(old, new)).unit("distance")

    def test_no_unreviewed_sources_or_redirects(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            folder = root / "profiles/a3"
            folder.mkdir(parents=True)
            path = folder / "distance.rs"
            path.write_bytes(self.source)
            self.assertEqual(a3.inventory(root), (self.source, self.top))
            (folder / "other.rs").touch()
            with self.assertRaises(ValueError):
                a3.inventory(root)
            (folder / "other.rs").unlink()
            path.unlink()
            path.symlink_to(native.ROOT / "profiles/a3/distance.rs")
            with self.assertRaises(ValueError):
                a3.inventory(root)

    def test_dependency_closure_and_revisions(self):
        base = self.graph()
        _, reverse = incremental.dependencies(base)
        for root in base:
            self.assertIn("distance", incremental.closure([root], reverse))
        self.assertEqual(incremental.closure(["credit"], reverse), {"credit", "exactSum", "distance"})
        for update, fact in ((dict(credit=(b"changed", b"sum")), "credit"),
                             (dict(credit=(b"add", b"changed")), "credit"),
                             (dict(proof=b"changed"), "provider"), (dict(revision="v2"), "adjust"),
                             (dict(top=dict(self.top, source="changed")), "distance")):
            changed = self.graph(**update)
            self.assertEqual([k for k in base if base[k] != changed[k]], [fact])

    def test_incomplete_circular_or_revoked_links(self):
        graph = self.graph()
        trial = incremental.Trial()
        roots = frozenset(a3.ROOTS)
        for key in graph:
            result = trial.compare(graph, roots, self.fail, revoked={key})
            self.assertEqual(result["refused"], ["distance"])
        del graph["exactSum"]
        with self.assertRaisesRegex(ValueError, "invalid premise"):
            trial.compare(graph, roots, self.fail)
        graph["exactSum"] = incremental.Fact(b"cycle", (("self", "distance"),))
        with self.assertRaises(CycleError):
            trial.compare(graph, roots, self.fail)

    def test_system_inventory_requires_local_and_external_audits(self):
        calls = dict(provider="strict", revision="v2", localAxioms=[], importAxioms=[],
                     callers=[dict(entry=k, axioms=[]) for k in a2.CALLERS])
        report = dict(calls=calls, root="Replay.distance", creditAxioms=["propext"], axioms=[])
        self.assertEqual(tuple(a3.findings(report, "strict", "v2")), a3.ROOTS)
        for key in report:
            with self.assertRaises(ValueError):
                a3.findings({k: v for k, v in report.items() if k != key}, "strict", "v2")
        for patch in (dict(root="Replay.available"), dict(axioms=["sorryAx"]), dict(creditAxioms=["bad"]),
                      dict(calls=dict(calls, revision="v1")), dict(calls=dict(calls, provider="remaining"))):
            with self.assertRaises(ValueError):
                a3.findings(dict(report, **patch), "strict", "v2")
        partial = deepcopy(report)
        partial["calls"]["callers"].pop()
        with self.assertRaises(ValueError):
            a3.findings(partial, "strict", "v2")
