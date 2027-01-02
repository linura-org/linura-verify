"""Authenticated snapshots remain diagnostic. The full build runs the isolated proof checks."""

from contextlib import contextmanager
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from examples.history import example  # noqa: E402
from tools import f3, i4, i5, native, storage, trust, verification, verify  # noqa: E402
from tools.evidence import canonical  # noqa: E402


class History(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.store = self.root / "objects"
        a, b = example(self.root)
        self.options = dict(objects=self.store, expect_before=a, expect_after=b)
        self.a, self.b = [self.root / (s + ".json") for s in ("before", "after")]
        self.left, self.right = [json.loads(p.read_bytes()) for p in (self.a, self.b)]
        self.subject = self.right["entries"][1]["subject"]
        self.record = json.loads((self.store / self.subject).read_bytes())

    def reject(self, **options):
        with patch.object(i4, "consumer", side_effect=AssertionError):
            report, code = verify.execute("diff", before=self.a, after=self.b, check_implication=True,
                                          **(self.options | options))
        self.assertEqual(code, 2)
        self.assertEqual(set(report), {"format", "operation", "reason"})
        return report["reason"]

    def repin(self, snapshot):
        data = canonical(snapshot)
        self.b.write_bytes(data)
        self.options["expect_after"] = trust.digest(data)

    def test_consumer_pins_are_required_in_order(self):
        for name in self.options:
            self.reject(**{name: None})
        self.assertEqual(self.reject(expect_before=self.options["expect_after"],
                                     expect_after=self.options["expect_before"]), "HISTORY_PIN_MISMATCH")
        self.repin(self.left)
        self.reject()

    def test_changes_to_any_binding_invalidate_the_pin_before_reading_objects(self):
        for key, value in (("target", "other"), ("configuration", "alt"), ("entry", "another"),
                           ("subject", self.left["entries"][1]["subject"]), ("assumptions", {"host": "stronger"}),
                           ("root", "unrelated"), ("semantics", "different"), ("evidence", "1" * 64)):
            changed = deepcopy(self.right)
            changed["entries"][1][key] = value
            self.b.write_bytes(canonical(changed))
            with patch.object(storage, "directory", side_effect=AssertionError):
                self.assertEqual(self.reject(), "HISTORY_PIN_MISMATCH")

    def test_swapped_image_edited_source_and_descriptor_fail(self):
        for digest in (self.record["image"]["sha256"], self.record["sources"]["lib.rs"]["sha256"], self.subject):
            path = self.store / digest
            saved = path.read_bytes()
            path.write_bytes(saved.replace(b"0", b"1", 1) if b"0" in saved else saved[::-1])
            self.reject()
            path.write_bytes(saved)
        path.unlink()
        path.symlink_to(self.a)
        self.reject()

    def test_wrong_semantics_and_malformed_references_even_when_repinned(self):
        for update in ({"model": "0" * 64}, {"extra": 1}, {"sources": {}}, {"image": None},
                       *({"image": self.record["image"] | {k: v}} for k, v in
                         (("kind", "source"), ("sha256", "../image"), ("revision", True),
                          ("bytes", native.MAX_PACKET + 1)))):
            data = canonical(self.record | update)
            digest = trust.digest(data)
            (self.store / digest).write_bytes(data)
            self.right["entries"][1]["subject"] = digest
            self.repin(self.right)
            self.reject()

    def test_typed_reference_cannot_alias_cached_source(self):
        fake = dict(self.record["sources"]["lib.rs"], kind="artifact")
        data = canonical(dict(self.record, image=fake))
        subject = trust.digest(data)
        (self.store / subject).write_bytes(data)
        self.right["entries"][1]["subject"] = subject
        self.repin(self.right)
        self.reject()

    def test_two_source_records_cannot_replace_both_stack_images(self):
        for matrix in (self.left, self.right):
            matrix["entries"][1]["subject"] = matrix["entries"][0]["subject"]
        with self.assertRaisesRegex(ValueError, "changed implementation profile"):
            i5.prepare(self.store, (self.left, self.right), i5.model())

    def test_capture_rejects_noncanonical_source_names_before_store_write(self):
        for name in ("../lib.rs", "Lib.rs", "util\\\\helper.rs", "util/Helper.rs", "util.rs/"):
            objects = self.root / ("invalid-" + name.replace("/", "-").replace("\\\\", "-"))
            files = {"lib.rs": b"pub fn echo(x:i16)->i16{x}", name: b"pub fn helper(x:i16)->i16{x}"}
            with self.subTest(name=name), self.assertRaises(ValueError):
                i5.capture(objects, files)
            self.assertFalse(objects.exists())

    def test_invalid_snapshots_cannot_touch_a_new_or_existing_store(self):
        new = self.root / "private"
        before = {p.name: p.read_bytes() for p in self.store.iterdir()}
        valid = {"lib.rs": b"pub fn echo(x:i16)->i16{x}"}
        long_path = {"a" * 1022 + ".rs": b"x"}
        wide = {chr(97 + i) * 1021 + ".rs": b"x" for i in range(16)}
        for files, image in ((valid | long_path, None), (valid | wide, b"target"),
                             (valid, b""), (valid, bytes(native.MAX_PACKET + 1)),
                             (valid | {"x.rs": b""}, None), (valid | {3: b"x"}, None),
                             ({"other.rs": b"x"}, None), ({"lib.rs": b"x" * 65537}, None),
                             ({f"x{i}.rs": b"x" for i in range(32)} | valid, None),
                             ({f"x{i}.rs": b"x" * 65536 for i in range(4)} | valid, b"stack")):
            for directory in (new, self.store):
                with self.subTest(directory=directory, files=len(files)), self.assertRaises(ValueError):
                    i5.capture(directory, files, image=image)
        self.assertFalse(new.exists())
        self.assertEqual(before, {p.name: p.read_bytes() for p in self.store.iterdir()})

    def test_exact_record_string_limit_survives_descriptor_replay(self):
        name = "a" * 1021 + ".rs"
        files = {"lib.rs": b"root", name: b"helper"}
        for image in (None, b"image"):
            key = i5.capture(self.store, files, image=image)
            record = i5.descriptor(self.store, key, i5.model())
            self.assertEqual(set(record["sources"]), set(files))
            self.assertEqual(record["image"] is not None, image is not None)

    def test_parent_map_mutation_during_publication_cannot_redirect_bytes(self):
        source = b"pub fn echo(x:i16)->i16{x}"
        files = {"lib.rs": source, "a/b_2.rs": b"helper"}
        prepare = storage.directory

        def intervening(*args, **kwargs):
            files.clear()
            files["../bad.rs"] = b"other"
            return prepare(*args, **kwargs)

        with patch.object(storage, "directory", side_effect=intervening):
            subject = i5.capture(self.store, files)
        descriptor = i5.descriptor(self.store, subject, i5.model())
        self.assertEqual(set(descriptor["sources"]), {"lib.rs", "a/b_2.rs"})
        self.assertEqual((self.store / descriptor["sources"]["lib.rs"]["sha256"]).read_bytes(), source)

    def test_repinned_invalid_subject_refused_before_any_source_lookup(self):
        for name in ("../lib.rs", "/lib.rs", "a//b.rs", "a/./b.rs", "a/../b.rs", "a\\b.rs",
                     "a-b.rs", "a.RS", "a.rs\n", "a\u0000.rs", "a/1b.rs", "a/\u00e9.rs"):
            sources = self.record["sources"] | {name: self.record["sources"]["lib.rs"]}
            data = canonical(self.record | {"sources": sources})
            key = trust.digest(data)
            (self.store / key).write_bytes(data)
            self.right["entries"][1]["subject"] = key
            self.repin(self.right)
            with self.subTest(name=name), patch.object(i5.object_reader, "read_object", side_effect=AssertionError):
                self.reject()

    def test_documented_example_pins(self):
        doc = (native.ROOT / "docs/decisions/0023-historical-implementations.md").read_text(encoding="utf-8")
        for side in ("before", "after"):
            self.assertIn("--expect-" + side + " " + self.options["expect_" + side], doc)

    def test_entry_signature_and_history_scope(self):
        for field, value in (("entry", "missing"), ("contract", dict(formula="credit"))):
            changed = deepcopy(self.right)
            changed["entries"][0][field] = value
            self.repin(changed)
            self.reject()
        self.assertNotIn("history", verification.diff(self.a, self.b))

    def test_source_closure_includes_private_helpers(self):
        files = {"lib.rs": b"mod util; pub fn echo(x:i16)->i16{util::helper(x)}",
                 "util.rs": b"pub fn helper(x:i16)->i16{x}"}
        def job(files):
            row = dict(self.right["entries"][0], subject=i5.capture(self.store, files))
            matrix = dict(self.right, entries=[row])
            return i5.prepare(self.store, (self.left, matrix), i5.model())[-1]
        original = job(files)
        changed = job(files | {"util.rs": files["util.rs"] + b"\n"})
        self.assertEqual(original[1], changed[1])
        for key in ("subject", "graph"):
            self.assertNotEqual(original[0][key], changed[0][key])
        with self.assertRaises(ValueError):
            job(files | {"unclaimed.rs": b"fn noop()->(){()}"})

    def test_evidence_bytes_must_match_but_cannot_prove_a_contract(self):
        data = b"untrusted bytes"
        digest = trust.digest(data)
        self.right["entries"][0]["evidence"] = digest
        self.repin(self.right)
        (self.store / digest).write_bytes(data + b"!")
        self.reject()
        (self.store / digest).write_bytes(data)
        jobs = i5.prepare(self.store, (self.left, self.right), i5.model())
        self.assertEqual(len(jobs), 4)

    def test_complete_history_and_last_worker_failure(self):
        @contextmanager
        def consumer(*args):
            yield "1" * 64, self.root, lambda name: name, None

        def replay(work, isolated, rows, data, *, target):
            self.assertEqual(target, (work / "scalar.f3").is_file())
            self.assertEqual(data, canonical(rows))
            return dict(entries=len(rows), axioms=[]) | (dict(target=[]) if target else {})

        with patch.object(i4, "consumer", consumer), patch.object(f3, "replay_table", side_effect=replay) as calls:
            report = verification.diff(self.a, self.b, **self.options)
            self.assertEqual(calls.call_count, 4)
            self.assertEqual(report["history"]["conformance"], "unproved")
            self.assertEqual(report["implication"], "unproved")
            self.assertIn("Authenticated against supplied pins", verify.human(report))
            self.assertIn("No contract implication checks performed", verify.human(report))
            self.assertNotIn("disposition", report)
            calls.side_effect = [{}, {}, {}, subprocess.TimeoutExpired("replay", 1)]
            error, code = verify.execute("diff", before=self.a, after=self.b, **self.options)
            self.assertEqual((code, error["reason"]), (5, "TIMEOUT"))
            self.assertNotIn("history", error)

    def test_audit_must_cover_exact_role_and_inventory(self):
        for target, row in ((True, dict(entries=1, axioms=[])), (False, dict(entries=1, axioms=[], target=[])),
                            (True, dict(entries=True, axioms=[], target=[])), (True, dict(entries=1, axioms=[], target=["sorryAx"])),
                            (False, dict(entries=2, axioms=[]))):
            with patch.object(f3.a1, "replay_packet", return_value=row), self.assertRaises(ValueError):
                f3.replay_table(None, None, [[]], b"", target=target)

    def test_cli_refuses_duplicate_pins_and_incomplete_options(self):
        args = [sys.executable, "-I", "-B", native.ROOT / "tools/verify.py", "diff", self.a, self.b,
                "--expect-before", self.options["expect_before"], "--json"]
        proc = subprocess.run(args, capture_output=True)
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(json.loads(proc.stdout)["operation"], "error")
        proc = subprocess.run(args + ["--expect-before", "0" * 64], capture_output=True)
        self.assertEqual((proc.returncode, proc.stdout), (2, b""))
