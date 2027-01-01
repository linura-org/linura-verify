"""Adversarial source-to-model checks for the scoped reborrow implementation."""

from pathlib import Path
import json
import subprocess
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import reborrow_source_map as mapping  # noqa: E402


class ReborrowSourceMap(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(__file__).resolve().parents[1]
        cls.path = cls.root / mapping.PROFILE
        cls.source = cls.path.read_bytes()

    def test_real_source_binds_all_scoped_obligations(self):
        report = mapping.map_source(mapping.PROFILE, self.source)
        self.assertEqual(report["format"], mapping.FORMAT)
        self.assertEqual(tuple(report["methods"]), mapping.METHODS)
        self.assertEqual(len(report["obligations"]), 5)

    def test_each_contract_mutation_is_rejected(self):
        for changed in mapping.controls(self.source):
            with self.subTest(changed=changed):
                with self.assertRaises(ValueError):
                    mapping.map_source(mapping.PROFILE, changed)

    def test_cli_reads_the_real_profile(self):
        result = subprocess.run([sys.executable, "-I", "-B", mapping.__file__, str(self.root)],
                                cwd=self.root, capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["source"], mapping.map_source(mapping.PROFILE, self.source)["source"])

    def test_omissions_are_invisible_to_values_but_change_return_paths(self):
        from tools import span_reborrow
        inputs = span_reborrow.sources(self.root)
        _, packet, result, controls, scope = mapping.prepare(inputs)
        rows, answers = json.loads(packet), json.loads(result)
        self.assertEqual((len(controls), len(rows), len(answers)), (4, 128, 128))
        self.assertEqual(rows[6], [[2, 1, 0], [[2, 1], [0]]])
        self.assertEqual(rows[7], [[3, 0], [[3, 0], []]])
        self.assertEqual(answers, [path == calls + tail for path, (calls, tail) in rows])
        self.assertEqual([all(answers[i:i+8]) for i in range(0, 128, 8)], [True] + [False] * 15)
        for driver in controls + [inputs["corpus.rs"].replace(b"finish(grand)", b"finish(child)")]:
            with self.assertRaises(ValueError):
                mapping.project(driver)
        observed = dict.fromkeys(span_reborrow.PHASES, span_reborrow.measurement(inputs, *span_reborrow.corpus()))
        mapping.validate(observed | {mapping.PHASE: scope})
        for bad in (None, {}, scope | {"omissions": 0}, scope | {"projection": "0"*64}):
            with self.assertRaises(ValueError):
                mapping.validate(observed | {mapping.PHASE: bad})

    def test_comments_extra_statements_and_receiver_substitutions(self):
        for old, new in ((b"release(self)", b"release(&self)"), (b"*slot = value;", b"*slot = value; *slot = 0;"),
                         (b"self.0.get(index)", b"self.0.get(0) /* self.0.get(index) */")):
            edited = self.source.replace(old, new)
            self.assertNotEqual(self.source, edited)
            with self.assertRaises(ValueError):
                mapping.map_source(mapping.PROFILE, edited)
        with self.assertRaises(ValueError):
            mapping.map_source(mapping.PROFILE, b"a" * (mapping.MAX_SOURCE+1))


if __name__ == "__main__":
    unittest.main()
