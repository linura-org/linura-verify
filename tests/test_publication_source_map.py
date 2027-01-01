"""Controls for the real atomic publication source mapping."""

from pathlib import Path
import json
import subprocess
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import publication_source_map as mapping, queue_publication as checks  # noqa: E402


class PublicationSourceMap(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(__file__).resolve().parents[1]
        cls.path = cls.root / mapping.PROFILE
        cls.source = cls.path.read_bytes()

    def test_real_profile_binds_all_handshake_orders(self):
        report = mapping.map_source(mapping.PROFILE, self.source)
        self.assertEqual(report["format"], mapping.FORMAT)
        self.assertEqual(report["orders"], {"poll": "Acquire", "publish": "Release",
                                             "read": "Relaxed", "return": "Release"})
        self.assertEqual(tuple(report["spans"]), ("wait", "producer", "consumer"))
        self.assertEqual(len(report["obligations"]), 6)

    def test_order_mutations_are_rejected(self):
        for changed in mapping.controls(self.source):
            with self.subTest(changed=changed):
                with self.assertRaises(ValueError):
                    mapping.map_source(mapping.PROFILE, changed)

    def test_path_and_unsafe_controls_fail_closed(self):
        with self.assertRaises(ValueError):
            mapping.map_source("other.rs", self.source)
        with self.assertRaises(ValueError):
            mapping.map_source(mapping.PROFILE, self.source.replace(b"forbid(unsafe_code)", b"allow(unsafe_code)"))

    def test_inverted_wait_early_release_and_extra_write_stay_rejected(self):
        pair = b"let word = payload.load(Ordering::Relaxed);\n                free.store(i + 1, Ordering::Release);"
        for code in (self.source.replace(b"observed == generation", b"observed != generation"),
                     self.source.replace(pair, b"free.store(i + 1, Ordering::Release);\n"
                                               b"                let word = payload.load(Ordering::Relaxed);"),
                     self.source.replace(b"acks.push(ack);", b"payload.store(0, Ordering::Relaxed); acks.push(ack);"),
                     self.source.replace(b"wait(&free, i)", b"wait(&ready, i)"),
                     self.source.replace(b"Ordering::Acquire", b"Ordering::SeqCst"),
                     self.source + b"// unreviewed body\n"):
            self.assertNotEqual(code, self.source)
            with self.subTest(code=code), self.assertRaises(ValueError):
                mapping.project(code)
            with self.assertRaises(ValueError):
                mapping.map_source(mapping.PROFILE, code)

    def test_each_source_mask_is_bound_to_coherence_and_occurrence(self):
        variants = list(mapping.variants(self.source))
        rows = json.loads(checks.projections(self.source))
        self.assertEqual(len({edges for _, edges in variants}), 8)
        self.assertEqual(sum(r["uniform"] for r in rows), 1)
        for (code, edges), row in zip(variants, rows, strict=True):
            self.assertEqual(mapping.sha256(code).hexdigest(), row["source"])
            self.assertEqual(edges[0], b"ready.store(i + 1, Ordering::Release)" in code)
            self.assertEqual(edges[2], b"free.store(i + 1, Ordering::Release)" in code)
            self.assertEqual(edges[1], b"counter.load(Ordering::Acquire)" in code)
            self.assertEqual(edges[1], edges[3])
            self.assertEqual(row["uniform"], all(edges))
            for key, label in (("distinct", "violation"), ("equal", "alias")):
                self.assertEqual(row[key]["order"], dict(zip(checks.EDGES, edges, strict=True)))
                self.assertEqual(checks.classify(row[key]), "forbidden" if all(edges) else label)
            if not all(edges):
                with self.assertRaises(ValueError):
                    mapping.map_source(mapping.PROFILE, code)
                with self.assertRaises(ValueError):
                    checks.decode(checks.transcript(), edges=edges)

    def test_byte_ranges_follow_the_actual_wait_and_worker_bodies(self):
        spans = mapping.repository_map(self.root)["spans"]
        end = 0
        for key in ("wait", "producer", "consumer"):
            row = spans[key]
            self.assertGreater(row["start"], end)
            end = row["end"]
            body = self.source[row["start"]:end]
            self.assertEqual(row["bytes"], mapping.sha256(body).hexdigest())
            self.assertTrue(body.startswith(b"fn wait(" if key == "wait" else b"scope.spawn(|| {"))
            self.assertTrue(body.endswith(b"}"))

    def test_missing_and_redirected_inputs_are_not_replaced(self):
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            with self.assertRaises(ValueError):
                mapping.report(root)
            (root / "profiles").symlink_to(self.root / "profiles", target_is_directory=True)
            with self.assertRaises(ValueError):
                mapping.report(root)

    def test_cli_is_diagnostic_and_reads_the_repository(self):
        root = self.root
        report = mapping.report(root)
        result = subprocess.run([sys.executable, "-I", "-B", mapping.__file__, str(root)],
                                check=True, capture_output=True, text=True, timeout=15)
        self.assertEqual(json.loads(result.stdout), json.loads(json.dumps(report)))
        self.assertTrue(report["diagnostic_only"])
