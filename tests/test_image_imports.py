"""Stack mappings stay outside both source-only J13 and public v1 admission."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import evidence, image_imports, native, object_decoder  # noqa: E402
from tools.evidence import canonical  # noqa: E402


class ImageImportsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.record = image_imports.capture()

    def test_artifact_has_an_independent_role(self):
        r = self.record
        self.assertEqual(image_imports.decode(canonical(r), r["model"]), [r["image"], r["sources"]["lib.rs"]])
        with self.assertRaises(ValueError):
            object_decoder.decode("mapping", canonical(r), r["model"])
        with self.assertRaises(ValueError):
            evidence.shape(r["image"], evidence.SCHEMA["$defs"]["ref"])
        self.assertTrue({"lean/ImageImports.lean", "tools/image_imports.py"}.isdisjoint(native.CONSUMER_INPUTS))

    def test_inventory_order_and_aliases(self):
        r = self.record
        common = r["sources"]["lib.rs"]
        other = evidence.reference("source", b"x")
        sources = {"lib.rs": common, "dir/a.rs": common, "e.rs": other}
        raw = canonical(dict(r, sources=sources))
        self.assertEqual(image_imports.decode(raw, r["model"]), [r["image"], common, other, common])
        new = evidence.reference("artifact", b"unrelated")
        changed = image_imports.decode(canonical(dict(r, sources=sources, image=new)), r["model"])
        self.assertEqual(changed, [new, common, other, common])

    def test_controls(self):
        rows = list(image_imports.probes(self.record))
        self.assertEqual(len({name for name, _, _ in rows}), 25)
        self.assertEqual({name for name, _, r in rows if r["imports"] is not None},
                         {"capture", "repeated", "min", "max"})

    def test_missing_and_malformed_inputs(self):
        r = self.record
        for field in r:
            with self.subTest(field=field), self.assertRaises(ValueError):
                image_imports.decode(canonical({k: v for k, v in r.items() if k != field}), r["model"])
        for bad in (b"", None, canonical([]), b"\xff\n", canonical(dict(r, image=[]))):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                image_imports.decode(bad, r["model"])

    def test_measurement(self):
        data = dict(cases=25, rejected=21, profile="F3/v1", max_image=native.MAX_PACKET)
        image_imports.validate({"j14.images": data})
        for change in (None, {}, dict(data, cases=True), dict(data, rejected=20), dict(data, max_image=1),
                       dict(data, profile="A5/v1"), dict(data, extra=0)):
            with self.assertRaises(ValueError):
                image_imports.validate({"j14.images": change})
