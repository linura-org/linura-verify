"""The exact linked module is a dependency of the checked external result."""

from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import a1, a2, f2, incremental  # noqa: E402


class CallLowering(unittest.TestCase):
    def test_image_only_changes_invalidate_exactly_the_root(self):
        graph = {"provider": incremental.Fact(b"proof"),
                 "distance": incremental.Fact(b"top", (("call", "provider"),))}
        base = f2.bind(graph, b"original")
        changed = f2.bind(graph, b"other")
        self.assertEqual([k for k in base if base[k] != changed[k]], ["module"])
        _, reverse = incremental.dependencies(base)
        self.assertEqual(incremental.closure(["module"], reverse), {"distance", "module"})
        self.assertEqual(incremental.closure(["provider"], reverse), {"distance", "provider"})
        denied = incremental.Trial().compare(base, frozenset(["distance"]), self.fail, revoked={"module"})
        self.assertEqual(denied["refused"], ["distance"])

    def test_no_source_only_or_substituted_target_report(self):
        source = dict(root="Replay.distance", axioms=[])
        target = dict(root="Replay.compiled", axioms=["propext"])
        report = dict(source=source, target=target)
        self.assertEqual(f2.findings(report), (source, target))
        for bad in (source, dict(target=target), dict(source=source), dict(report, target=source),
                    dict(report, target=dict(target, axioms=["Quot.sound"])), dict(report, extra=True)):
            with self.assertRaises(ValueError):
                f2.findings(bad)

    def test_module_inventory_and_call_order(self):
        with TemporaryDirectory() as tmp:
            work = Path(tmp).resolve()
            callers = b"".join(bytes([i]) * a1.PAIRS for i in (1, 2))
            system = bytes([3]) * a1.PAIRS
            expected = (callers + system) * 2
            for name in f2.NAMES:
                (work / (name + ".f2")).write_bytes(name.encode("ascii"))

            def lower(result):
                def execute(module, *, cwd, limit):
                    self.assertEqual((module, cwd, limit), ("F2Corpus.lean", work, len(expected)))
                    return result
                return f2.lower(work, execute, "checker", callers, system)

            images, actual = lower(expected)
            self.assertEqual(actual, expected)
            self.assertEqual(len(images), len(f2.PROVIDERS) * len(a2.REVISIONS))
            for bad in (expected[:-1], expected[:len(expected) // 2], (callers[::-1] + system) * 2):
                with self.assertRaises(ValueError):
                    lower(bad)
            (work / "remaining-v2.f2").write_bytes(images["remaining-v1"])
            with self.assertRaisesRegex(ValueError, "aliased"):
                lower(expected)
            with self.assertRaisesRegex(ValueError, "changed"):
                f2.recheck(work, images)
            (work / "other.f2").touch()
            with self.assertRaisesRegex(ValueError, "scope"):
                lower(expected)
