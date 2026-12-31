"""Cross-check topology controls against the relay fixture and measurement path."""

from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from test_graph_replay import worker  # noqa: E402
from tools import a4, benchmark, graph_checks, graph_replay, native, paired_graph, real_workload  # noqa: E402


class PairedGraph(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        files = a4.read_crate(ROOT / "profiles/relay")
        context = graph_checks.scope("a" * 64)
        measurements = []
        with benchmark.collect(measurements), redirect_stdout(StringIO()):
            with benchmark.phase("graph", context=graph_replay.digest(context), checker="a" * 64):
                graph_checks.scenarios(files, context, worker, lambda _: None)
        cls.rows = {r["phase"]: r["details"] for r in measurements}
        graph_checks.validate(cls.rows)

    def test_selective_work_and_complete_controls(self):
        for label, selected, roots in (("private", 3, 1), ("shared", 5, 2),
                                       ("remove", 2, 1), ("detached", 1, 0)):
            case = "paired." + label
            self.assertEqual(len(self.rows[case]["changed"]), 1)
            self.assertEqual(len(self.rows[case]["affected"]), selected)
            self.assertEqual(len(self.rows[case + ".selective"]["selected"]), selected)
            self.assertEqual(len(self.rows[case + ".full"]["selected"]), 7)
            self.assertEqual(len(self.rows[case]["roots"]), roots)
            self.assertEqual(self.rows[case]["roots"], self.rows["graph." + label + ".selective"]["selected"])
        self.assertEqual(self.rows["paired.remove"]["before"]["edges"], 7)
        self.assertEqual(self.rows["paired.remove"]["after"]["edges"], 6)
        self.assertEqual(self.rows["paired.detached"]["baseline"], self.rows["graph.repair"]["subject"])

    def test_no_missing_or_extra_phases(self):
        for name in self.rows:
            if name.startswith("paired."):
                with self.subTest(name=name), self.assertRaisesRegex(ValueError, "paired"):
                    graph_checks.validate({k: v for k, v in self.rows.items() if k != name})
        with self.assertRaisesRegex(ValueError, "paired"):
            graph_checks.validate(self.rows | {"paired.stale": self.rows["paired.remove"]})

    def test_crossed_context_edit_and_pending_rows_rejected(self):
        for phase, change in (
                ("graph", dict(checker="b" * 64)),
                ("paired.private", dict(roots=["refund::net"])),
                ("paired.remove", dict(subject=self.rows["paired.private"]["subject"])),
                ("paired.shared", dict(result_hash=self.rows["paired.private"]["result_hash"])),
                ("paired.private", dict(affected=self.rows["paired.private"]["affected"][::-1])),
                ("paired.detached.selective", dict(selected=[])),
                ("paired.remove.full", dict(reused=["/charge::net"]))):
            rows = deepcopy(self.rows)
            rows[phase].update(change)
            with self.subTest(phase=phase), self.assertRaisesRegex(ValueError, "paired"):
                graph_checks.validate(rows)

    def test_reconstruct_against_original_rust_sources(self):
        files = a4.read_crate(ROOT / "profiles/relay")
        files["refund.rs"] += b"\n"
        with patch.object(a4, "read_crate", return_value=files), self.assertRaisesRegex(ValueError, "scope"):
            graph_checks.validate(self.rows)

    def test_packet_size_must_match_each_reconstructed_batch(self):
        for label in ("private", "shared", "remove", "detached"):
            for mode in ("selective", "full"):
                name = f"graph.{label}.{mode}"
                size = self.rows[name]["packet_bytes"]
                if not size:
                    self.assertEqual(name, "graph.detached.selective")
                    continue
                for replacement in (1, size + 1):
                    rows = deepcopy(self.rows)
                    rows[name]["packet_bytes"] = replacement
                    with self.subTest(name=name, size=replacement), self.assertRaisesRegex(ValueError, "paired A4 packet"):
                        graph_checks.validate(rows)

    def test_selective_full_swap_detected_by_cold_membership(self):
        files = a4.read_crate(ROOT / "profiles/relay")
        before, after, scope = paired_graph.fixture(
            files, graph_checks.edit(files, "private"), graph_checks.ROOTS, b"test")
        with self.assertRaisesRegex(ValueError, "cold rows"):
            paired_graph.measure("private", before, after, dict(scope, affected=sorted(before)))

    def test_preview_cli_has_no_measurements(self):
        result = subprocess.check_output(
            [sys.executable, "-I", "-B", str(ROOT / "tools/paired_graph.py"), "--preview"], timeout=30)
        raw = json.loads(result)
        self.assertIs(raw["measured"], False)
        self.assertIs(raw["diagnostic_only"], True)
        self.assertEqual(raw["topology"]["detached"]["affected"], ["/correction::identity"])
        self.assertEqual(raw["topology"]["detached"]["roots"], [])
        self.assertNotIn("tools/paired_graph.py", native.CONSUMER_INPUTS)

    def test_report_requires_validated_work_and_keeps_costs_separate(self):
        with self.assertRaises(ValueError):
            paired_graph.report({"measurements": []})
        phases = {name: dict(details=benchmark.comparable(row), cpu_ns=10, wall_ns=25)
                  for name, row in self.rows.items()}
        phases["graph.private.invalidation"]["wall_ns"] = 101
        phases["paired.private.full"]["wall_ns"] = 55
        sample = dict(phases=phases, run=1, benchmark_workload="f" * 64)
        with patch.object(real_workload, "summarize", return_value=sample) as validated:
            result = paired_graph.report({"input": "test"})
            validated.assert_called_once_with({"input": "test"}, native.ROOT)
        self.assertTrue(result["diagnostic_only"])
        self.assertEqual(result["unpaired_controls"], ["fallback", "stale", "repair"])
        first = result["pairs"]["private"]
        self.assertEqual(first["a4_invalidation_ns"]["wall"], 101)
        self.assertEqual(first["hash_callbacks"]["full"]["wall_ns"], 55)
        self.assertEqual(first["a4_callbacks"]["full"]["wall_ns"], 25)
        self.assertEqual(result["pairs"]["detached"]["a4_callbacks"]["selective"]["workers"], 0)
