"""The experimental inventory cannot select its own required scope."""

from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import a1, evidence, native, r0, repository  # noqa: E402


class Entries(unittest.TestCase):
    def setUp(self):
        self.paths = a1.requested(native.ROOT)
        self.sources = {k: path.read_bytes() for k, path in self.paths.items()}
        models = repository.read_json(native.ROOT / "contracts/arithmetic-v1.json")["models"]
        self.spec = dict(profile="A1/v1", entries=[
            dict(name=k, source=v.decode("ascii"), witnesses=models[k]["witnesses"] if k in models else
                 {"then": [255, 254, 255], "else": [255, 255, 0]}) for k, v in self.sources.items()])

    def inventory(self, spec=None):
        return a1.inventory(evidence.canonical(self.spec if spec is None else spec), self.sources)

    def test_scope_and_bindings(self):
        self.assertEqual(list(self.paths), ["credit", "remaining", "threshold"])
        models = self.inventory()
        self.assertEqual(models["threshold"]["parameters"], ["value", "limit"])
        self.assertEqual(models["threshold"]["result"], ["if_gt", ["slot", 0], ["slot", 1],
                                                          ["slot", 0], ["byte", 0]])
        self.assertFalse(any("A1" in p or "a1" in p for p in native.CONSUMER_INPUTS))
        self.assertEqual(native.ENTRIES, ("credit", "remaining"))

    def test_incomplete_or_ambiguous_inventory(self):
        rows = self.spec["entries"]
        for entries in ([], rows[:-1], rows * 2, rows[::-1], [rows[0], rows[0], rows[2]],
                        rows[:2] + [dict(rows[-1], witnesses={"then": [1, 0, 1]})]):
            with self.subTest(entries=entries), self.assertRaises(ValueError):
                self.inventory(dict(self.spec, entries=entries))
        for patch in (dict(profile="R0"), dict(revision=1)):
            with self.assertRaises(ValueError):
                self.inventory(dict(self.spec, **patch))

    def test_swapped_parameters_even_with_unchanged_body(self):
        self.sources["threshold"] = self.sources["threshold"].replace(b"value: u8, limit", b"limit: u8, value")
        with self.assertRaisesRegex(ValueError, "source mismatch"):
            self.inventory()

    def test_unknown_and_redirected_units(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            folder = root / "profiles/a1"
            folder.mkdir(parents=True)
            for name in ("credit.rs", "Unsafe.rs", "use.rs", "extra.py", "x.y.rs", ".rs"):
                (folder / name).touch()
                with self.assertRaises(ValueError):
                    a1.requested(root)
                (folder / name).unlink()
            (folder / "other.rs").symlink_to(self.paths["threshold"])
            with self.assertRaises(ValueError):
                a1.requested(root)

    def test_full_graph_and_context(self):
        models = self.inventory()
        build = dict(flags=r0.compiler_flags(native.HOST), rust="test",
                     mappings={k: r0.Parser(v).unit(k) for k, v in self.sources.items()})
        plan = a1.plan(models, build, "checker")
        for roots in plan["roots"].values():
            self.assertEqual([r["claim"] for r in roots], list("BDEFST"))
            self.assertEqual(roots[0]["direction"], "source-to-model")
        for changed in (a1.plan(models, dict(build, rust="other"), "checker"),
                        a1.plan(models, build, "other")):
            self.assertNotEqual(changed["subject"], plan["subject"])
        for field in ("flags", "mappings"):
            altered = deepcopy(build)
            altered[field].clear()
            with self.assertRaises(ValueError):
                a1.plan(models, altered, "checker")

    def test_wrong_or_partial_findings(self):
        rows = [dict(entry=name, index=i, axioms=[]) for i, name in enumerate(self.paths)]
        a1.check_rows(rows, self.paths)
        for invalid in ([], rows[:-1], rows[::-1], [dict(rows[0], index=False), *rows[1:]],
                        [*rows[:-1], dict(rows[-1], axioms=["sorryAx"])]):
            with self.assertRaises(ValueError):
                a1.check_rows(invalid, self.paths)

    def test_last_pair_and_truncated_trace(self):
        corpus = bytes(len(self.paths) * a1.PAIRS)
        a1.compare(self.paths, corpus, corpus)
        with self.assertRaisesRegex(ValueError, "incomplete"):
            a1.compare(self.paths, corpus, corpus[:-1])
        with self.assertRaisesRegex(ValueError, r"threshold\(255, 255\)"):
            a1.compare(self.paths, corpus, corpus[:-1] + b"1")
