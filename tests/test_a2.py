"""Check selection, binding and invalidation independently of the native run."""

from copy import deepcopy
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import a2, native, r0  # noqa: E402


class Calls(unittest.TestCase):
    def setUp(self):
        self.sources, self.calls = a2.inventory(native.ROOT)
        self.providers = {k: (k.encode(), b"proof") for k in a2.PROVIDERS}

    def test_slot_resolution_and_scope(self):
        for name, slots in (("available", [0, 1]), ("shortfall", [1, 0])):
            data = self.sources[name]
            symbol, start, end, *args = self.calls[name]["result"]
            self.assertEqual((symbol, data[start:end], args), ("adjust", b"adjust", slots))
            self.assertEqual([use[3] for use in self.calls[name]["uses"]], slots)
            with self.assertRaises(r0.SourceError):
                r0.Parser(data).unit(name)

    def test_rejects_unknown_calls_and_argument_expressions(self):
        source = self.sources["available"]
        for call in (b"adjust(x, y)", b"crate::available(x, y)", b"crate::adjust(x)",
                     b"crate::adjust(x, z)", b"crate::adjust(y, x + y)", b"crate::adjust(x, adjust(x, y))"):
            with self.subTest(call=call), self.assertRaises(r0.SourceError):
                a2.CallParser(source.replace(b"crate::adjust(x, y)", call)).unit("available")

    def test_no_implicit_inventory_expansion(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            folder = root / "profiles/a2"
            folder.mkdir(parents=True)
            for name, source in self.sources.items():
                (folder / (name + ".rs")).write_bytes(source)
            self.assertEqual(a2.inventory(root), (self.sources, self.calls))
            path = folder / "new.rs"
            path.write_bytes(b"")
            with self.assertRaises(ValueError):
                a2.inventory(root)
            path.unlink()
            caller = folder / "available.rs"
            caller.unlink()
            with self.assertRaises(ValueError):
                a2.inventory(root)
            caller.symlink_to(folder / "shortfall.rs")
            with self.assertRaises(ValueError):
                a2.inventory(root)

    def test_definition_source_and_proof_are_separate_dependencies(self):
        def graph(**change):
            args = dict(checker="c", calls=self.calls, provider="strict", source=b"s", packet=b"p", revision="v1")
            return a2.dependencies(**dict(args, **change))

        base = graph()
        for patch, affected in ((dict(source=b"t"), "provider"), (dict(packet=b"q"), "provider"),
                                (dict(revision="v2"), "adjust"), (dict(checker="d"), "adjust")):
            other = graph(**patch)
            self.assertEqual([k for k in base if base[k] != other[k]], [affected])
        for patch in (dict(provider="other"), dict(revision="v3"), dict(calls={}),
                      dict(calls={"available": self.calls["available"]})):
            with self.assertRaises(ValueError):
                graph(**patch)

    def test_selective_replay_and_cold_disagreement(self):
        seen = []

        def check(provider, revision, selected, source, packet):
            seen.append((provider, revision, selected))
            return {k: a2.canonical([provider, revision, k]) for k in selected}

        trace = a2.differential("checker", self.calls, self.providers, check)
        self.assertEqual(len(seen), 9)
        self.assertEqual(trace["unchanged"]["reused"], list(a2.CALLERS))
        for case in ("replacement", "definition"):
            self.assertEqual(trace[case]["rechecked"], list(a2.CALLERS))
        seen.clear()

        def changed(*args):
            rows = check(*args)
            if len(seen) == 3:
                rows["available"] = b"{}"
            return rows

        with self.assertRaisesRegex(ValueError, "disagreement"):
            a2.differential("checker", self.calls, self.providers, changed)

    def test_partial_ambiguous_or_untrusted_reports(self):
        request = dict(provider="strict", revision="v1", callers=list(a2.CALLERS))
        rows = [dict(entry=name, axioms=["propext"]) for name in a2.CALLERS]
        result = dict(request, localAxioms=[], importAxioms=[], callers=rows)
        self.assertEqual(list(a2.findings(result, request)), list(a2.CALLERS))
        for patch in (dict(provider="credit"), dict(revision="v2"), dict(callers=rows[:1]),
                      dict(callers=rows[::-1]), dict(callers=rows[:1] * 2), dict(extra=True),
                      dict(localAxioms=["sorryAx"]), dict(importAxioms=["Classical.choice"])):
            with self.assertRaises(ValueError):
                a2.findings(dict(result, **patch), request)
        bad = deepcopy(result)
        bad["callers"][1]["axioms"] = ["sorryAx"]
        with self.assertRaises(ValueError):
            a2.findings(bad, request)
