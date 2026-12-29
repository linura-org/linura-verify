"""Rejection tests for the scalar target harness. Kernel controls run in make check."""

from copy import deepcopy
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import a5, f3  # noqa: E402
from tools.evidence import canonical  # noqa: E402


class ScalarLowering(unittest.TestCase):
    def test_typed_inventory_and_encoding(self):
        rows = [["zero", [0], [[0, 0, 0, 0]]], ["echo", [1, 1], [[1, 0]]]]
        target = deepcopy(rows)
        for row in target:
            row[2].append([12])
        image = f3.HEADER + canonical(target)
        self.assertEqual(f3.inspect(image, rows), target)
        for bad in (image[:-1], image + b" ", image.replace(b"v1", b"v0"),
                    image.replace(b"echo", b"else"), image.replace(b"[1,1]", b"[1,true]"),
                    image.replace(b"[1,0]", b"[1,false]"), image.replace(b"[12]", b"[7]"),
                    f3.HEADER + canonical(target[::-1]), f3.HEADER + canonical(target[:1])):
            with self.assertRaises(ValueError):
                f3.inspect(bad, rows)

    def test_all_arities_and_result_kinds(self):
        rows, axes, expected = f3.stress_cases()
        table = {name: (sig, code, grid, value) for (name, sig, code), grid, value
                 in zip(rows, axes, expected.splitlines(), strict=True)}
        results = set()
        for n in range(33):
            sig, code, grid, value = table[f"call{n}"]
            other, _, inputs, output = table[f"pick{n}"]
            self.assertEqual(len(sig), n + 1)
            self.assertEqual(other, [sig[0], *reversed(sig[1:])])
            self.assertEqual(inputs, grid[::-1])
            self.assertEqual(value, output)
            self.assertEqual(code[:-1], [[a5.LOAD, i] for i in reversed(range(n))])
            self.assertEqual(rows[code[-1][1]][0], f"pick{n}")
            results.add(sig[0])
        self.assertEqual(results, set(range(len(a5.TYPES))))
        self.assertEqual([table[k][-1] for k in ("upper", "lower", "unused", "lazy", "nested", "fault")],
                         [b"overflow", b"underflow", b"underflow", b"3", b"7", b"overflow"])

    def test_synthetic_calls_cannot_replace_the_reviewed_artifact(self):
        _, _, expected = f3.stress_cases()
        with TemporaryDirectory() as tmp:
            work = Path(tmp)
            path = work / "scalar.f3"
            path.write_bytes(b"reviewed")
            with self.assertRaisesRegex(ValueError, "composition disagreement"):
                f3.exercise_calls(work, lambda *args, **kwargs: expected[::-1])
            self.assertEqual(path.read_bytes(), b"reviewed")
