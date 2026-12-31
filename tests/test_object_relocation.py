"""Negative controls for inert object relocation and loading."""

from hashlib import sha256
from pathlib import Path
import sys
import unittest
from tempfile import TemporaryDirectory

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

    def test_changed_entry_base_startup_and_relocation_fields_are_rejected(self):
        obj = object_relocation.object_manifest(
            "leaf", b"\0" * 16, RELATION, exports=("entry", "alternate"),
            relocations=({"offset": 0, "symbol": "entry", "width": 8,
                          "target_root": LEAF_ROOT, "addend": 0},),
            startup=("crt0",),
        )
        linked = object_relocation.link((obj,), entry="entry", startup=("crt0",), load_base=0x4000)
        pins = dict(**independent_pins(obj, entry="entry", startup=("crt0",), load_base=0x4000))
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
        for candidate in variants:
            with self.assertRaisesRegex(ValueError, "manifest"):
                object_relocation.load(candidate, **pins)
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

    @unittest.skipUnless((ROOT / "lean" / "F6.lean").is_file(), "requires the repository F6 fixture")
    def test_real_repository_file_cli_input_is_regular_data(self):
        path = ROOT / "lean" / "F6.lean"
        obj = object_relocation.manifest_from_path(path, sha256(path.read_bytes()).hexdigest())
        self.assertGreater(len(obj["bytes"]), 100)
        self.assertEqual(obj["object_sha256"], sha256(path.read_bytes()).hexdigest())


if __name__ == "__main__":
    unittest.main()
