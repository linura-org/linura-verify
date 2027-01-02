"""J13 concrete imports are development comparisons with no public replay authority."""

import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import assurance, decoder_checks, i5, native, object_checks, object_decoder, reader_checks  # noqa: E402
from tools.evidence import canonical, reference  # noqa: E402


class ObjectDecoderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.package = decoder_checks.capture()

    def test_exact_capture_and_edge_order(self):
        package = self.package
        decode = object_decoder.decode
        before, after = [reference("mapping", raw) for raw in package.mappings]
        self.assertNotEqual(before, after)
        self.assertEqual(decode("configuration", package.index, package.model), [after, before, before])
        left, right = [decode("mapping", raw, package.model) for raw in package.mappings]
        self.assertEqual(left, list(json.loads(package.mappings[0])["sources"].values()))
        self.assertEqual(right, list(json.loads(package.mappings[1])["sources"].values()))
        self.assertEqual(sum(a != b for a, b in zip(left, right, strict=True)), 1)
        self.assertGreater(len(left), 1)
        self.assertCountEqual(set(r["sha256"] for r in left + right),
                              [reference("source", raw)["sha256"] for raw in package.files])
        self.assertEqual(decode("source", b"\x00\xff", package.model), [])

    def test_historical_name_policy_keeps_the_narrower_import_limit(self):
        # The I5 descriptor accepts longer names than the J13 and J14
        # development profiles. Both import checks must still reject them.
        from tools import image_imports
        with TemporaryDirectory() as work:
            store = Path(work)
            for image in (None, b"target"):
                for width in (128, 129):
                    name = "a/" + "b" * (width - 5) + ".rs"
                    files = {"lib.rs": b"root", name: b"helper"}
                    subject = i5.capture(store, files, image=image)
                    record = i5.descriptor(store, subject, i5.model())
                    self.assertIn(name, record["sources"])

                    def imports():
                        raw = (store / subject).read_bytes()
                        return (object_decoder.decode("mapping", raw, i5.model()) if image is None
                                else image_imports.decode(raw, i5.model()))

                    if width == 128:
                        self.assertEqual(len(imports()), 2 + int(image is not None))
                    else:
                        with self.assertRaises(ValueError):
                            imports()

    def test_differential_controls(self):
        rows = list(decoder_checks.probes(self.package))
        cases = {name: outcome["imports"] for name, _, outcome in rows}
        self.assertEqual(len(cases), len(rows))
        self.assertEqual({name for name, deps in cases.items() if deps is not None},
                         {"original", "index", "opaque", "files-1", "files-4", "files-32", "nested",
                          "label-1", "label-128", "mapping-1", "mapping-9", "mapping-10",
                          "mapping-999", "mapping-1000", "mapping-16384"})
        self.assertTrue({"wrong-role", "wrong-model", "duplicate", "duplicate-source", "unsorted",
                         "wrong-role-ref", "escape", "redirect", "files-5", "files-33", "mapping-16385",
                         "empty-source", "file-limit", "absent", "binary", "too-large"} <= cases.keys())
        self.assertEqual(len(cases["files-32"]), 32)

    def test_different_consumer_model_and_strict_references(self):
        model = "f" * 64
        leaf = reference("source", b"opaque bytes")
        obj = dict(format=i5.FORMAT, model=model, profile="A5/v1", image=None,
                   sources={"lib.rs": leaf, "a_2/a3/b.rs": leaf})
        self.assertEqual(object_decoder.decode("mapping", canonical(obj), model), [leaf, leaf])
        for bad in (dict(leaf, bytes=True), dict(leaf, revision=True), dict(leaf, sha256="F" * 64),
                    dict(leaf, missing=None), [], None, dict(leaf, kind="request")):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                object_decoder.decode("mapping", canonical(dict(obj, sources={"lib.rs": bad})), model)
        for key in ("", "a.b", "1abc", ".", "a/b", "abc-", "x" * 129):
            with self.subTest(key=key), self.assertRaises(ValueError):
                index = dict(format=object_decoder.FORMAT, mappings={key: reference("mapping", canonical(obj))})
                object_decoder.decode("configuration", canonical(index), model)

    def test_one_snapshot_for_all_paths(self):
        p = self.package
        checks, trials = assurance.record_suite(p.index)
        suite = assurance.transport(checks, trials)
        objects = list(object_checks.probes(checks, trials, p.index))
        store = object_checks.extend(suite, objects)
        cases = list(decoder_checks.certificates(p, objects, trials, checks, store))
        rows = {name: case for name, case, _ in cases}
        self.assertEqual(len(cases), len(rows))
        self.assertEqual({name for name, _, result in cases if result}, {"decoded-complete", "decoded-reverse"})
        for case in rows.values():
            kinds = {suite["objects"][item["objectId"]]["ref"]["kind"] for item in case["decoder"]}
            self.assertTrue(kinds.isdisjoint({"configuration", "mapping", "source"}))
        full = rows["decoded-complete"]["entries"]
        omitted = rows["decoded-omit-shared"]["entries"]
        self.assertEqual([e["objectId"] for e in full], [e["objectId"] for e in omitted])
        # Every object remains reachable when only one incoming use disappears.
        self.assertEqual({canonical(d) for e in full for d in e["deps"]},
                         {canonical(d) for e in omitted for d in e["deps"]})
        self.assertEqual(sum(len(e["deps"]) for e in full), sum(len(e["deps"]) for e in omitted) + 1)
        with TemporaryDirectory() as work:
            reads = list(reader_checks.probes(suite, cases, store, work))
        self.assertEqual({name for name, _, r in reads if r["verified"]}, set(rows))
        self.assertEqual({name for name, _, r in reads if r["reference"]},
                         {"decoded-complete", "decoded-reverse"})
        for fault in ("short", "long", "missing", "changed"):
            self.assertEqual(sum(name.startswith(f"decoded-{fault}-") and not r["verified"]
                                 for name, _, r in reads), 1 + len(p.mappings) + len(p.files))

    def test_benchmark_and_scope(self):
        phase = "j13.decoder"
        cases = list(decoder_checks.probes(self.package))
        data = dict(cases=len(cases), rejected=sum(x["imports"] is None for _, _, x in cases),
                    files=len(self.package.files), mappings=len(self.package.mappings))
        decoder_checks.validate_measurement({phase: data})
        for change in (dict(rejected=False), dict(rejected=0), dict(cases=data["rejected"]), dict(files=1),
                       dict(mappings=1), dict(cases=None)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                decoder_checks.validate_measurement({phase: data | change})
        with self.assertRaises(ValueError):
            decoder_checks.validate_measurement({})
        self.assertTrue({"lean/ObjectDecoder.lean", "tools/object_decoder.py", "tools/decoder_checks.py"}
                        .isdisjoint(native.CONSUMER_INPUTS))


if __name__ == "__main__":
    unittest.main()
