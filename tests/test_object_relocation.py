"""Negative controls for inert object relocation and loading."""

from hashlib import sha256
import os
from pathlib import Path
import sys
import unittest
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import object_relocation  # noqa: E402


RELATION = sha256(b"F6 relation").hexdigest()
LEAF_ROOT = sha256(b"\0" * 16).hexdigest()
CALLEE_ROOT = sha256(b"ret").hexdigest()


def independent_pins(obj, *, entry, startup, load_base):
    return dict(
        expected_roots=(obj["object_sha256"],),
        expected_relations=(obj["relation"],),
        expected_manifest_root=object_relocation.manifest_root(
            (obj,), entry=entry, startup=startup, load_base=load_base),
    )


def sample():
    return object_relocation.object_manifest(
        "leaf", b"\0" * 16, RELATION, exports=("entry",),
        relocations=({"offset": 0, "symbol": "entry", "width": 8, "target_root": LEAF_ROOT},),
        startup=("crt0",),
    )


class RelocationTests(unittest.TestCase):
    def test_link_and_load_preserve_exact_roots(self):
        obj = sample()
        linked = object_relocation.link((obj,), entry="entry", startup=("crt0",), load_base=0x4000)
        result = object_relocation.load(linked, expected_roots=(obj["object_sha256"],), expected_relations=(RELATION,), expected_manifest_root=object_relocation.manifest_root((obj,), entry="entry", startup=("crt0",), load_base=0x4000))
        self.assertEqual(result["entry"], "entry")
        self.assertEqual(int.from_bytes(linked["image"][:8], "little"), 0x4000)

    def test_relocation_can_resolve_a_later_reviewed_object(self):
        caller = object_relocation.object_manifest(
            "caller", b"\0" * 8, RELATION, exports=("caller",),
            relocations=({"offset": 0, "symbol": "callee", "width": 8, "target_root": CALLEE_ROOT},),
        )
        callee = object_relocation.object_manifest("callee", b"ret", RELATION, exports=("callee",))
        linked = object_relocation.link((caller, callee), entry="caller", load_base=0x2000)
        self.assertEqual(int.from_bytes(linked["image"][:8], "little"), 0x2010)

    def test_changed_relocation_target_is_rejected(self):
        obj = sample()
        changed = dict(obj, relocations=(dict(obj["relocations"][0], symbol="other"),))
        with self.assertRaisesRegex(ValueError, "relocation"):
            object_relocation.link((changed,), entry="entry", startup=("crt0",))

    def test_distinct_patch_sites_can_reference_the_same_symbol(self):
        first = {"offset": 0, "symbol": "entry", "width": 8, "target_root": LEAF_ROOT}
        second = dict(first, offset=8, addend=3)
        obj = object_relocation.object_manifest(
            "leaf", b"\0" * 16, RELATION, exports=("entry",), relocations=(first, second))
        pins = independent_pins(obj, entry="entry", startup=(), load_base=0x2000)
        linked = object_relocation.link((obj,), entry="entry", load_base=0x2000)
        image = (0x2000).to_bytes(8, "little") + (0x2003).to_bytes(8, "little")
        self.assertEqual(linked["image"], image)
        self.assertEqual(object_relocation.load(linked, **pins)["image_sha256"], sha256(image).hexdigest())

        reordered = dict(obj, relocations=obj["relocations"][::-1])
        candidate = object_relocation.link((reordered,), entry="entry", load_base=0x2000)
        self.assertEqual(candidate["image"], image)
        with self.assertRaisesRegex(ValueError, "manifest commitment changed"):
            object_relocation.load(candidate, **pins)

    def test_repeated_symbol_does_not_allow_duplicate_or_overlapping_sites(self):
        first = {"offset": 0, "symbol": "entry", "width": 8, "target_root": LEAF_ROOT}
        for offset in (0, 1, 7):
            with self.subTest(offset=offset), self.assertRaisesRegex(ValueError, "overlapping relocation fields"):
                object_relocation.object_manifest(
                    "leaf", b"\0" * 16, RELATION, exports=("entry",),
                    relocations=(first, dict(first, offset=offset)))

    def test_partial_overlap_cannot_overwrite_a_relocation(self):
        with self.assertRaisesRegex(ValueError, "overlapping relocation fields"):
            object_relocation.object_manifest(
                "leaf", b"\0" * 16, RELATION, exports=("entry", "alt"),
                relocations=({"offset": 0, "symbol": "entry", "target_root": LEAF_ROOT},
                             {"offset": 7, "symbol": "alt", "target_root": LEAF_ROOT, "width": 4}))

    def test_changed_target_bytes_are_rejected(self):
        caller = object_relocation.object_manifest(
            "caller", b"\0" * 8, RELATION, exports=("caller",),
            relocations=({"offset": 0, "symbol": "callee", "width": 8,
                          "target_root": CALLEE_ROOT},),
        )
        changed = object_relocation.object_manifest("callee", b"bad", RELATION,
                                                    exports=("callee",))
        with self.assertRaisesRegex(ValueError, "target root"):
            object_relocation.link((caller, changed), entry="caller", load_base=0x2000)

    def test_startup_drift_and_object_root_drift_are_rejected(self):
        obj = sample()
        changed = dict(obj, startup=("different",))
        with self.assertRaisesRegex(ValueError, "startup"):
            object_relocation.link((changed,), entry="entry", startup=("different",))
        linked = object_relocation.link((obj,), entry="entry", startup=("crt0",))
        with self.assertRaisesRegex(ValueError, "identity"):
            object_relocation.load(linked, expected_roots=("0" * 64,), expected_relations=(RELATION,),
                                   expected_manifest_root=object_relocation.manifest_root((obj,), entry="entry", startup=("crt0",), load_base=0x1000))

    def test_load_requires_independent_nonempty_pins(self):
        obj = sample()
        linked = object_relocation.link((obj,), entry="entry", startup=("crt0",))
        with self.assertRaisesRegex(ValueError, "pins"):
            object_relocation.load(linked, expected_roots=(), expected_relations=(),
                                   expected_manifest_root="")

    def test_rebuilt_objects_cannot_hide_behind_declared_pins(self):
        reviewed = object_relocation.object_manifest("callee", b"ret", RELATION, exports=("entry",))
        pins = independent_pins(reviewed, entry="entry", startup=(), load_base=0x1000)
        for data, relation in ((b"bad", RELATION), (b"ret", sha256(b"alternate").hexdigest())):
            with self.subTest(data=data, relation=relation):
                other = object_relocation.object_manifest("callee", data, relation, exports=("entry",))
                rebuilt = object_relocation.link((other,), entry="entry")
                forged = dict(rebuilt, object_roots=pins["expected_roots"],
                              relations=pins["expected_relations"],
                              manifest_root=pins["expected_manifest_root"])
                with self.assertRaisesRegex(ValueError, "rebuilt object identity changed"):
                    object_relocation.load(forged, **pins)

    def test_entry_must_be_exported_even_with_forged_symbols(self):
        obj = sample()
        with self.assertRaisesRegex(ValueError, "entry is not an exported symbol"):
            object_relocation.link((obj,), entry="ghost", startup=("crt0",))
        linked = object_relocation.link((obj,), entry="entry", startup=("crt0",))
        pins = independent_pins(obj, entry="entry", startup=("crt0",), load_base=0x1000)
        forged = dict(linked, entry="ghost", symbols={"entry": 0x1000, "ghost": 0x1000})
        with self.assertRaisesRegex(ValueError, "entry is not an exported symbol"):
            object_relocation.load(forged, **pins)
        for symbols in ({}, {"entry": 0x1001}, {"entry": 4096.0}, forged["symbols"], None):
            with self.subTest(symbols=symbols), self.assertRaisesRegex(ValueError, "symbol table"):
                object_relocation.load(dict(linked, symbols=symbols), **pins)

    def test_digests_are_exact_lowercase_ascii_hex(self):
        for invalid in ("+" + "a" * 63, "a_" + "a" * 62, " " + "1" * 63,
                        "A" * 64, "１" * 64, "1" * 63, "1" * 65):
            with self.subTest(invalid=invalid), self.assertRaisesRegex(ValueError, "relation digest"):
                object_relocation.object_manifest("obj", b"x", invalid)

    def test_ordered_metadata_changes_even_with_identical_image(self):
        def leaf(name="leaf", exports=("entry", "alt"), reverse=False):
            rows = ({"offset": 0, "symbol": "entry", "target_root": LEAF_ROOT},
                    {"offset": 8, "symbol": "alt", "target_root": LEAF_ROOT})
            return object_relocation.object_manifest(
                name, b"\0" * 16, RELATION, exports=exports,
                relocations=rows[::-1] if reverse else rows, startup=("boot", "crt0"))

        obj = leaf()
        startup = ("boot", "crt0")
        pins = independent_pins(obj, entry="entry", startup=startup, load_base=0x1000)
        original = object_relocation.link((obj,), entry="entry", startup=startup)
        for other, deps in ((leaf(name="other"), startup), (leaf(exports=("alt", "entry")), startup),
                            (leaf(reverse=True), startup), (obj, startup[::-1])):
            candidate = object_relocation.link((other,), entry="entry", startup=deps)
            self.assertEqual(candidate["image"], original["image"])
            with self.assertRaisesRegex(ValueError, "manifest commitment changed"):
                object_relocation.load(dict(candidate, manifest_root=pins["expected_manifest_root"]), **pins)
        with self.assertRaisesRegex(ValueError, "declared manifest commitment changed"):
            object_relocation.load(dict(original, manifest_root="0" * 64), **pins)

    def test_changed_entry_base_startup_and_relocation_fields_are_rejected(self):
        obj = object_relocation.object_manifest(
            "leaf", b"\0" * 16, RELATION, exports=("entry", "alternate"),
            relocations=({"offset": 0, "symbol": "entry", "width": 8,
                          "target_root": LEAF_ROOT, "addend": 0},),
            startup=("crt0",),
        )
        linked = object_relocation.link((obj,), entry="entry", startup=("crt0",), load_base=0x4000)
        pins = independent_pins(obj, entry="entry", startup=("crt0",), load_base=0x4000)
        self.assertEqual(linked["manifest_root"], pins["expected_manifest_root"])
        variants = [
            object_relocation.link((obj,), entry="alternate", startup=("crt0",), load_base=0x4000),
            object_relocation.link((obj,), entry="entry", startup=("crt0",), load_base=0x5000),
            object_relocation.link((object_relocation.object_manifest(
                "leaf", b"\0" * 16, RELATION, exports=("entry", "alternate"),
                relocations=({"offset": 0, "symbol": "entry", "width": 8,
                              "target_root": LEAF_ROOT, "addend": 0},), startup=("crt0", "boot")),),
                entry="entry", startup=("crt0", "boot"), load_base=0x4000),
            object_relocation.link((object_relocation.object_manifest(
                "leaf", b"\0" * 16, RELATION, exports=("entry", "alternate"),
                relocations=({"offset": 1, "symbol": "entry", "width": 8,
                              "target_root": LEAF_ROOT, "addend": 0},), startup=("crt0",)),),
                entry="entry", startup=("crt0",), load_base=0x4000),
            object_relocation.link((object_relocation.object_manifest(
                "leaf", b"\0" * 16, RELATION, exports=("entry", "alternate"),
                relocations=({"offset": 0, "symbol": "entry", "width": 4,
                              "target_root": LEAF_ROOT, "addend": 0},), startup=("crt0",)),),
                entry="entry", startup=("crt0",), load_base=0x4000),
            object_relocation.link((object_relocation.object_manifest(
                "leaf", b"\0" * 16, RELATION, exports=("entry", "alternate"),
                relocations=({"offset": 0, "symbol": "entry", "width": 8,
                              "target_root": LEAF_ROOT, "addend": 1},), startup=("crt0",)),),
                entry="entry", startup=("crt0",), load_base=0x4000),
            object_relocation.link((object_relocation.object_manifest(
                "leaf", b"\0" * 16, sha256(b"other relation").hexdigest(),
                exports=("entry", "alternate"),
                relocations=({"offset": 0, "symbol": "entry", "width": 8,
                              "target_root": LEAF_ROOT, "addend": 0},), startup=("crt0",)),),
                entry="entry", startup=("crt0",), load_base=0x4000),
            object_relocation.link((object_relocation.object_manifest(
                "leaf", b"\0" * 16, RELATION, exports=("entry", "alternate"),
                relocations=({"offset": 0, "symbol": "alternate", "width": 8,
                              "target_root": LEAF_ROOT, "addend": 0},), startup=("crt0",)),),
                entry="entry", startup=("crt0",), load_base=0x4000),
        ]
        labels = ("entry", "base", "startup", "offset", "width", "addend", "relation", "symbol")
        for field, candidate in zip(labels, variants, strict=True):
            reason = "linked object identity changed" if field == "relation" else "manifest commitment changed"
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, reason):
                object_relocation.load(candidate, **pins)
            # The candidate cannot repair a changed manifest by repeating the original root.
            with self.subTest(masked=field), self.assertRaisesRegex(ValueError, reason):
                object_relocation.load(dict(candidate, manifest_root=pins["expected_manifest_root"]), **pins)
        changed_target = object_relocation.object_manifest(
            "leaf", b"\0" * 16, RELATION, exports=("entry", "alternate"),
            relocations=({"offset": 0, "symbol": "entry", "width": 8,
                          "target_root": sha256(b"other target").hexdigest(), "addend": 0},),
            startup=("crt0",),
        )
        with self.assertRaisesRegex(ValueError, "target root"):
            object_relocation.link((changed_target,), entry="entry", startup=("crt0",), load_base=0x4000)

    def test_invalid_load_and_tampered_image_are_rejected(self):
        obj = sample()
        with self.assertRaisesRegex(ValueError, "load address"):
            object_relocation.link((obj,), entry="entry", startup=("crt0",), load_base=3)
        large = object_relocation.object_manifest(
            "large", bytes(object_relocation.LOAD_ALIGNMENT + 1), RELATION, exports=("entry",))
        with self.assertRaisesRegex(ValueError, "linked image exceeds limit"):
            object_relocation.link((large,), entry="entry",
                                   load_base=object_relocation.MAX_LOAD - object_relocation.LOAD_ALIGNMENT)
        linked = object_relocation.link((obj,), entry="entry", startup=("crt0",))
        with self.assertRaisesRegex(ValueError, "stale or altered"):
            object_relocation.load(
                dict(linked, image=linked["image"][:-1] + b"X"),
                **independent_pins(obj, entry="entry", startup=("crt0",), load_base=0x1000),
            )

    def test_cli_input_read_is_bounded(self):
        with TemporaryDirectory() as temporary:
            path = Path(temporary) / "oversized"
            path.write_bytes(b"x" * (object_relocation.MAX_OBJECT_BYTES + 1))
            with self.assertRaisesRegex(ValueError, "exceeds object byte limit"):
                object_relocation.manifest_from_path(path, RELATION)

    def test_cli_rejects_nonregular_inputs_and_growth_during_read(self):
        with TemporaryDirectory() as temporary:
            path = Path(temporary) / "object"
            path.write_bytes(b"data")
            alias = path.with_suffix(".symlink")
            alias.symlink_to(path)
            fifo = path.with_suffix(".fifo")
            os.mkfifo(fifo)
            for other in (alias, fifo, path.parent):
                with self.subTest(path=other), self.assertRaisesRegex(ValueError, "regular non-symlink"):
                    object_relocation.manifest_from_path(other, RELATION)
            with patch.object(os, "open", wraps=os.open) as opened:
                with patch.object(os, "read", side_effect=[b"data!", b""]):
                    with self.assertRaisesRegex(ValueError, "changed during bounded read"):
                        object_relocation.manifest_from_path(path, RELATION)
                self.assertTrue(opened.call_args.args[1] & os.O_NONBLOCK)
                self.assertTrue(opened.call_args.args[1] & os.O_NOFOLLOW)

    @unittest.skipUnless((ROOT / "lean" / "F6.lean").is_file(), "requires the repository F6 fixture")
    def test_real_repository_file_cli_input_is_regular_data(self):
        path = ROOT / "lean" / "F6.lean"
        obj = object_relocation.manifest_from_path(path, sha256(path.read_bytes()).hexdigest())
        self.assertGreater(len(obj["bytes"]), 100)
        self.assertEqual(obj["object_sha256"], sha256(path.read_bytes()).hexdigest())


if __name__ == "__main__":
    unittest.main()
