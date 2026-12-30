"""Check the transfer observations independently of the executable corpus."""

from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import fixed_buffer, native, owned_buffer as owners  # noqa: E402


class OwnedBuffer(unittest.TestCase):
    def test_return_identity_and_drop_order(self):
        pop, push, stop = 0, 1, 2
        self.assertEqual(owners.observe(0, [push, pop, stop, push]), bytes([1, 0, 0, 0, 1, 1]))
        self.assertEqual(owners.observe(2, [push, push, stop, push]),
                         bytes([0, 1, 1, 0, 2, 1, 2, 2, 2, 1]))
        ops = [push, push, pop, push, stop, pop]
        self.assertEqual(owners.observe(1, ops), bytes([0, 1, 1, 2, 1, 1, 1, 0, 0, 1, 4, 3, 2, 1, 4]))
        self.assertEqual(owners.observe(1, ops, swap=True),
                         bytes([0, 1, 1, 1, 1, 2, 2, 0, 0, 1, 4, 3, 1, 2, 4]))
        self.assertEqual(owners.observe(1, ops, leak=True),
                         bytes([0, 1, 1, 2, 1, 1, 1, 0, 0, 1, 4, 2, 2, 1]))

    def test_every_prefix_partitions_the_issued_owners(self):
        data, answer, leak, swap, counts = owners.corpus()
        self.assertEqual(counts, dict(cases=1825, issued=1540, early=1510, leaks=532, exchanges=89))
        self.assertEqual(len({answer, leak, swap}), 3)
        pos = offset = 0
        capacities = set()
        for capacity, ops in owners.cases():
            capacities.add(capacity)
            self.assertEqual(data[pos:pos + 2 + len(ops)], bytes((capacity, len(ops))) + ops)
            pos += 2 + len(ops)
            issued, released, live = [], [], []
            for token, op in enumerate(ops, 1):
                if op == 2:
                    break
                if op == 1:
                    issued.append(token)
                returned, length = answer[offset:offset+2]
                offset += 2
                if returned:
                    released.append(returned)
                self.assertLessEqual(length, capacity)
                live = list(answer[offset:offset+length])
                offset += length
                self.assertEqual(sorted(released + live), issued)
            self.assertEqual(answer[offset], len(issued))
            offset += 1
            self.assertEqual(list(answer[offset:offset+len(issued)]), released + live[::-1])
            offset += len(issued)
        self.assertEqual((pos, offset), (len(data), len(answer)))
        self.assertEqual(capacities, {0, 1, 2, 4, 8})

    def test_witnesses_are_required(self):
        source = fixed_buffer.sources(native.ROOT / "profiles/ownership", owners.RUST)["owned.rs"]
        self.assertEqual(len({source, *owners.controls(source)}), 3)
        for changed in (b"", source * 2):
            with self.assertRaises(ValueError):
                list(owners.controls(changed))
        with patch.object(owners, "cases", return_value=[(0, b"")]), self.assertRaises(ValueError):
            owners.corpus()

    def test_exact_native_units_and_no_redirects(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            folder = root / "crate"
            folder.mkdir()
            for name in owners.RUST:
                (folder / name).write_bytes(b"// fixture")
            self.assertEqual(set(fixed_buffer.sources(folder, owners.RUST)), set(owners.RUST))
            (folder / "extra.rs").write_bytes(b"")
            with self.assertRaises(ValueError):
                fixed_buffer.sources(folder, owners.RUST)
            (folder / "extra.rs").unlink()
            (root / "alias").symlink_to(folder)
            with self.assertRaises(ValueError):
                fixed_buffer.sources(root / "alias", owners.RUST)
            (folder / "owned.rs").unlink()
            with self.assertRaises(ValueError):
                fixed_buffer.sources(folder, owners.RUST)
            (folder / "owned.rs").symlink_to(folder / "corpus.rs")
            with self.assertRaises(ValueError):
                fixed_buffer.sources(folder, owners.RUST)

    def test_separate_scope_and_no_consumer_inputs(self):
        scope = dict(subject="b" * 64, corpus="c" * 64, expected="d" * 64, **owners.COUNTS)
        observed = {name: scope for name in ("ownership.model", "ownership.rust", "ownership.controls")}
        owners.validate(observed)
        with self.assertRaises(ValueError):
            fixed_buffer.validate(observed)
        for name in observed:
            with self.assertRaises(ValueError):
                owners.validate({k: v for k, v in observed.items() if k != name})
            for key in scope:
                with self.assertRaises(ValueError):
                    owners.validate({**observed, name: {**scope, key: False}})
        with self.assertRaises(ValueError):
            owners.validate({name: dict(scope, leaks=0) for name in observed})
        paths = {f"lean/{name}.lean" for name in owners.MODEL} | {"tools/owned_buffer.py"}
        paths.update("profiles/ownership/" + name for name in owners.RUST)
        self.assertTrue(paths.isdisjoint(native.CONSUMER_INPUTS))
