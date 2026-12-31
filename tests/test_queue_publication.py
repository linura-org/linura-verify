"""C5 distinguishes the observed generation from value-only FIFO behavior."""

from collections import Counter
from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import evidence, queue_publication as q  # noqa: E402


class Publication(unittest.TestCase):
    def test_each_half_is_necessary_for_the_model_guarantee(self):
        for index, edge in enumerate(q.EDGES):
            with self.subTest(edge=edge):
                # Lose either ready half to read the initial value.
                # Lose either return half to read the next payload too soon.
                versions = [0, 2] if index < 2 else [2, 2]
                case = q.trial(q.STRONG, [0, 7, 9], versions)
                self.assertEqual(q.classify(case), "forbidden")
                case["order"][edge] = False
                self.assertEqual(q.classify(case), "violation")
                self.assertEqual(q.classify(dict(case, items=[7, 7, 7])), "alias")
                self.assertEqual(q.classify(dict(case, versions=[1, 2])), "fresh")

    def test_read_read_coherence_and_unmatched_generations(self):
        case = q.trial((False,) * 4, [0, 7, 7], [2, 1])
        self.assertEqual(q.classify(case), "forbidden")
        self.assertEqual(q.classify(dict(case, versions=[2, 2])), "alias")
        for change in (dict(ready=[1, 1]), dict(free=[0, 0]), dict(items=[0, 7]),
                       dict(versions=[1, 3]), dict(ready=[]), dict(free=[1, 1]),
                       dict(versions=[-1, 2]), dict(versions=[True, 2]), dict(ready=[True, 2]),
                       dict(order=dict(case["order"], acquireFree=1))):
            self.assertEqual(q.classify(dict(case, **change)), "invalid")

    def test_corpus_and_output_inventory(self):
        cases = list(q.matrix())
        self.assertEqual(len({evidence.canonical(case) for case in cases}), 2422)
        self.assertEqual(Counter(map(q.classify, cases)),
                         dict(forbidden=1716, violation=294, alias=294, fresh=112, invalid=6))
        self.assertTrue(all(q.classify(case) in ("invalid", "forbidden", "fresh")
                            for case in cases if all(case["order"].values())))
        rows = ["alias", "violation"]
        q.compare(rows, b"alias\nviolation\n")
        for altered in (b"violation\nalias\n", b"alias\n", b"alias\nviolation\nextra\n"):
            with self.assertRaises(ValueError):
                q.compare(rows, altered)

    def test_stamps_payload_and_size(self):
        items = bytes([7, 7])
        raw = q.transcript(items)
        self.assertEqual(q.decode(raw, items), q.trial(q.STRONG, [0, 7, 7], [1, 2]))
        for data in (raw[1:], raw + b"x", raw[:8] * 2, raw[8:] + raw[:8]):
            with self.assertRaises(ValueError):
                q.decode(data, items)
        for pos in range(len(raw)):
            data = bytearray(raw)
            data[pos] ^= 1
            with self.subTest(byte=pos), self.assertRaises(ValueError):
                q.decode(bytes(data), items)
        # Replacing just the generation on an equal value must also fail.
        with self.assertRaises(ValueError):
            q.decode(raw[:13] + b"\x01" + raw[14:], items)

    def test_no_relaxed_driver_even_if_host_values_agree(self):
        source = q.driver(q.native.ROOT / "profiles/publication")
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp).resolve()
            driver = folder / "handoff.rs"
            for edge in (b"Acquire", b"Release"):
                driver.write_bytes(source.replace(edge, b"Relaxed", 1))
                with self.assertRaises(ValueError):
                    q.driver(folder)
            driver.write_bytes(source)
            (folder / "extra.rs").write_bytes(source)
            with self.assertRaises(ValueError):
                q.driver(folder)
            if sys.platform == "linux":
                driver.unlink()
                (folder / "extra.rs").unlink()
                driver.symlink_to(q.native.ROOT / "profiles/publication/handoff.rs")
                with self.assertRaises(ValueError):
                    q.driver(folder)

    def test_measurement_binds_inputs_and_both_phases(self):
        data = q.transcript()
        cases = [*q.matrix(), q.decode(data)]
        row = q.scope(q.replay.identity(q.sources(q.native.ROOT)), evidence.canonical(cases), data)
        first, second = q.PHASES
        q.validate({first: row, second: row})
        with self.assertRaises(ValueError):
            q.validate({first: row})
        for key in ("corpus", "transcript", "rounds", "outcomes", "subject"):
            changed = deepcopy(row)
            changed[key] = "b" * 64
            with self.assertRaises(ValueError):
                q.validate({first: row, second: changed})
            with self.assertRaises(ValueError):
                q.validate({first: changed, second: changed})
