"""J10 preflight and real consumer file checks."""

from pathlib import Path
import os
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import evidence, object_reader, reader_checks, reference_checks, storage  # noqa: E402

RECORDS = (b"x",) * 4
REF = evidence.reference("model", b"model")


class BudgetTests(unittest.TestCase):
    def rejected_before_io(self, refs, records=RECORDS):
        with patch.object(storage, "directory") as directory, patch.object(storage, "read_regular") as read:
            with self.assertRaises(ValueError):
                object_reader.read_snapshot(None, records, refs)
            directory.assert_not_called()
            read.assert_not_called()

    def test_actual_record_lengths_and_inclusive_aggregate_limit(self):
        objects = [dict(REF, sha256=f"{i:064x}", bytes=evidence.MAX_OBJECT) for i in range(4)]
        objects[-1]["bytes"] -= sum(map(len, RECORDS))
        self.assertEqual(object_reader.preflight(RECORDS, objects), objects)
        self.rejected_before_io(objects, RECORDS[:-1] + (b"xx",))
        objects[-1]["bytes"] += 1
        self.rejected_before_io(objects)
        for records in (RECORDS[:3], RECORDS + (b"x",), (bytearray(b"x"),) + RECORDS[1:]):
            self.rejected_before_io([REF], records)

    def test_byte_limit_stops_iteration_at_first_excess(self):
        def excess():
            for i in range(4):
                yield dict(REF, sha256=f"{i:064x}", bytes=evidence.MAX_OBJECT)
            self.fail("consumed another entry beyond the byte budget")

        self.rejected_before_io(excess())

    def test_each_record_must_fit_independently_of_total(self):
        for i, kind in enumerate(object_reader.RECORDS):
            for length in (0, evidence.MAX_RECORD, evidence.MAX_RECORD + 1):
                with self.subTest(kind=kind, length=length):
                    records = RECORDS[:i] + (b"x" * length,) + RECORDS[i + 1:]
                    if length == evidence.MAX_RECORD:
                        self.assertEqual(object_reader.preflight(records, [REF]), [REF])
                    else:
                        self.rejected_before_io([REF], records)

    def test_count_includes_metadata_and_stops_on_first_excess(self):
        refs = [dict(REF, sha256=f"{i:064x}") for i in range(evidence.MAX_COUNT - 4)]
        self.assertEqual(object_reader.preflight(RECORDS, refs), refs)

        def excess():
            yield from refs
            yield REF
            self.fail("consumed more entries after count exceeded")

        self.rejected_before_io(excess())

    def test_reject_conflicts_and_invalid_references_before_first_open(self):
        self.rejected_before_io([REF, REF])
        self.rejected_before_io([REF, dict(REF, bytes=2)])
        for change in (dict(revision=True), dict(revision=1.0), dict(revision=2), dict(bytes=True),
                       dict(bytes=0), dict(bytes=evidence.MAX_OBJECT + 1), dict(sha256="A" * 64),
                       dict(sha256="../outside"), dict(kind="unknown"), dict(path="file"),
                       *(dict(kind=k) for k in object_reader.RECORDS)):
            with self.subTest(change=change):
                self.rejected_before_io([REF, dict(REF, sha256="0" * 64) | change])

    def test_reused_input_dictionary_cannot_retarget_an_earlier_read(self):
        other = evidence.reference("proof", b"proof")

        def mutable():
            item = dict(REF)
            yield item
            item.update(other)
            yield item

        self.assertEqual(object_reader.preflight(RECORDS, mutable()), [REF, other])


@unittest.skipUnless(sys.platform == "linux", "private consumer store")
class SnapshotTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()

    def test_graph_refusal_cannot_mask_an_early_read_failure(self):
        objects = [dict(ref=reference_checks.literal(REF), raw=list(b"model"))]
        suite = dict(objects=objects, requests=[dict(recordId=0, rawId=0)], blobs=[list(b"x")],
                     checks=[dict(graphId=0, bundleId=0, decisionId=0)])
        case = dict(requestId=0, entries=[dict(objectId=0)])
        rows = list(reader_checks.probes(suite, [("refused", case, None)], None, self.root))
        self.assertEqual(rows[0][2], dict(verified=True, reference=None))
        for field in (False, 1, None):
            bad = evidence.canonical(dict(caseId=0, verified=field, reference=None))
            with self.assertRaisesRegex(ValueError, "disagreement"):
                reference_checks.compare_fields(rows, [bad], stage="J10")

    def test_binary_objects_read_once_in_order_and_stable_after_return(self):
        raw = b"\0\xff\r\n"
        refs = [evidence.reference(kind, raw) for kind in ("proof", "witness")]
        paths = [self.root / ref["sha256"] for ref in refs]
        for path in paths:
            path.write_bytes(raw)
        with patch.object(storage, "read_regular", wraps=storage.read_regular) as read:
            snapshot = object_reader.read_snapshot(self.root, RECORDS, refs)
        self.assertEqual([call.args[:2] for call in read.call_args_list], [(p, len(raw)) for p in paths])
        for path in paths:
            path.unlink()
        self.assertEqual(snapshot, (raw, raw))

    def test_wrong_size_or_digest_at_second_file_stops_the_read(self):
        refs = [evidence.reference(kind, b"abc") for kind in ("model", "source", "mapping")]
        (self.root / refs[0]["sha256"]).write_bytes(b"abc")
        second = self.root / refs[1]["sha256"]
        for data in (b"ab", b"abc" + b"x" * 10000, b"abd"):
            second.write_bytes(data)
            with patch.object(storage, "read_regular", wraps=storage.read_regular) as read:
                with self.assertRaisesRegex(ValueError, "wrong object"):
                    object_reader.read_snapshot(self.root, RECORDS, refs)
                self.assertEqual(read.call_count, 2)
        with patch.object(storage, "read_regular", side_effect=[b"abc", OSError("interrupted")]):
            with self.assertRaises(OSError):
                object_reader.read_snapshot(self.root, RECORDS, refs)

    def test_missing_redirected_special_and_nonprivate_inputs_fail(self):
        path = self.root / REF["sha256"]
        other = self.root / "other"
        other.write_bytes(b"model")
        with self.assertRaises(ValueError):
            object_reader.read_snapshot(self.root, RECORDS, [REF])
        path.symlink_to(other)
        with self.assertRaises(ValueError):
            object_reader.read_snapshot(self.root, RECORDS, [REF])
        path.unlink()
        os.mkfifo(path)
        with self.assertRaises(ValueError):
            object_reader.read_snapshot(self.root, RECORDS, [REF])
        path.unlink()
        path.write_bytes(b"model")
        self.root.chmod(0o755)
        with self.assertRaises(ValueError):
            object_reader.read_snapshot(self.root, RECORDS, [REF])
