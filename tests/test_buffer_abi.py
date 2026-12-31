"""By-value field rules, complete foreign calls and controls that never execute a bad layout."""

from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import buffer_abi as abi, native  # noqa: E402


class BufferAbi(unittest.TestCase):
    def test_bad_length_precedes_bad_tag_and_spares_stay_hidden(self):
        for tag in range(256):
            for n in (3, 255):
                self.assertEqual(abi.reply(bytes([n, 42, 99, tag, 0])), bytes([4, 0, 0, 0, 0]))
            if tag > 1:
                self.assertEqual(abi.reply(bytes([2, 42, 99, tag, 1])), bytes([5, 0, 0, 0, 0]))
        self.assertEqual(abi.reply(bytes([0, 42, 99, 0, 0])), bytes([1, 0, 0, 0, 0]))
        self.assertEqual(abi.reply(bytes([1, 0, 99, 0, 0])), bytes([0, 0, 1, 0, 0]))
        self.assertEqual(abi.reply(bytes([1, 42, 99, 0, 1])), bytes([1, 0, 1, 42, 0]))

    def test_accept_and_reject_every_value(self):
        calls = set(abi.requests())
        self.assertEqual(len(calls), 4346)
        for x in range(256):
            for n in (0, 1, 2):
                a = x ^ 165
                b = (a + 17) % 256
                request = bytes([n, a, b, 1, x])
                self.assertIn(request, calls)
                expected = ([2, 0, 1, x, 0], [2, 0, 2, a, x], [3, x, 2, a, b])[n]
                self.assertEqual(abi.reply(request), bytes(expected))

    def test_both_fault_controls_and_framing(self):
        data, outputs, counts = abi.corpus()
        self.assertEqual(counts, dict(calls=4352, outcomes=[771, 1536, 516, 258, 506, 765],
                                      swapped=2310, discarded=256))
        good = outputs["normal"]
        for transcript in outputs.values():
            self.assertEqual(b"".join(transcript[i:i+5] for i in range(0, len(transcript), 10)), data)
        for actual in (good[:-1], good+b"x", outputs["swapped"], outputs["discarded"], good[10:]+good[:10]):
            with self.assertRaises(ValueError):
                abi.compare(good, actual)
        self.assertEqual(len(abi.mutations(abi.sources(native.ROOT))), 3)
        with self.assertRaises(ValueError):
            abi.replace(b"twice twice", b"twice", b"once")

    def test_only_the_expected_layout_failure_counts(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            clang = path / "clang"
            errors = b"error: static assertion failed: reply status\nerror: static assertion failed: reply value\n"
            failure = subprocess.CalledProcessError
            for effect in (None, failure(1, [], output=errors.splitlines()[0]),
                           failure(2, [], output=errors), failure(1, [], output=b"error: missing tool")):
                with patch.object(native, "run_tool", side_effect=effect), self.assertRaises(ValueError):
                    abi.reject_layout(clang, path, b"example")
            with patch.object(native, "run_tool", side_effect=failure(1, [], output=errors)) as call:
                abi.reject_layout(clang, path, b"example")
                call.assert_called_once()
                self.assertIn("-fsyntax-only", call.call_args.args[0])

    def test_exact_source_inventory_and_pinned_tool_only(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp).resolve()
            for name in abi.FILES:
                (path / name).write_bytes(b"fixture")
            self.assertEqual(set(abi.fixture(path)), set(abi.FILES))
            (path / "clang").write_bytes(b"unreviewed")
            with self.assertRaises(ValueError):
                abi.fixture(path)
            with self.assertRaisesRegex(ValueError, "unreviewed ABI clang"):
                abi.tools(path / "lean")
            (path / "clang").unlink()
            (path / "caller.c").unlink()
            with self.assertRaises(ValueError):
                abi.fixture(path)
            try:
                (path / "caller.c").symlink_to(path / "export.rs")
            except OSError:
                self.skipTest("symlinks unavailable")
            with self.assertRaises(ValueError):
                abi.fixture(path)

    def test_measurements_and_consumer_independence(self):
        scope = abi.measurement(abi.sources(native.ROOT), *abi.corpus())
        observed = dict.fromkeys(abi.PHASES, scope)
        abi.validate(observed)
        for phase in observed:
            with self.assertRaises(ValueError):
                abi.validate({name: row for name, row in observed.items() if name != phase})
        for field in scope:
            with self.assertRaises(ValueError):
                abi.validate(dict.fromkeys(abi.PHASES, dict(scope, **{field: None})))
        self.assertTrue({"tools/buffer_abi.py", "lean/BufferAbi.lean", "lean/BufferAbiTests.lean",
                         *("profiles/buffer_abi/" + name for name in abi.FILES)}.isdisjoint(native.CONSUMER_INPUTS))
