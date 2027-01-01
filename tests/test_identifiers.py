"""Cross-check the diagnostic roadmap against the independent claim and release inventories."""

from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from examples.release_coverage import example  # noqa: E402
from test_pipeline import make_capture, observe  # noqa: E402
from tools import benchmark, evidence, identifiers, pipeline, pipeline_timing, release_coverage, repository  # noqa: E402


class Inventory(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.docs = repository.documents()
        cls.roadmap = cls.docs[repository.ROOT / "ROADMAP.md"]
        cls.architecture = cls.docs[repository.ROOT / "ARCHITECTURE.md"]
        cls.policy = cls.docs[repository.ROOT / "docs/qualification.md"]
        cls.claims = repository.read_json(repository.ROOT / "contracts/claims.json")

    def index(self, *, roadmap=None, policy=None, claims=None):
        return identifiers.inventory(self.architecture, roadmap or self.roadmap,
                                     policy or self.policy, claims or self.claims)

    def test_scoped_navigation_is_generated(self):
        index = self.index()
        self.assertTrue(index["diagnostic_only"])
        self.assertEqual(set(index["profiles"]), {"M0", "R0"})
        self.assertIn("X8", index["milestones"])
        self.assertNotIn("R0", index["milestones"])
        self.assertEqual(index["milestones"]["B1"]["requires"], ["B2"])
        self.assertEqual(index["historical_labels"]["A, B · Partial construction"], ["B3", "B4"])
        self.assertEqual(index["historical_labels"]["J · Proof coverage"], ["J16"])
        self.assertEqual(len([q for group in index["qualification_cases"].values() for q in group]), 21)
        self.assertEqual(list(index["validation_gates"].values()), list(repository.RELEASE_GATES))
        self.assertIn("\n".join(identifiers.status(index)), self.docs[repository.ROOT / "STATUS.md"])

    def test_wrong_owner_name_cycle_target_dependency_and_alias(self):
        for old, new in (("`A2` | A", "`A2` | B"), ("`A2` | A", "`A1` | A"),
                         ("Direct calls | A1", "Termination | A1"), ("Direct calls | A1", "Direct calls | A3"),
                         ("Direct calls | A1", "Direct calls | A0"), ("Direct calls | A1", "Direct calls | A1, A1"),
                         ("`X8`", "`X18`"), ("`X8` | X", "`R8` | R"), ("H5 · Evaluation | H4", "H5 · Evaluation | U9"),
                         ("Single-writer retries | E6", "Single-writer retries | E7"),
                         ("J · Proof coverage | J16", "J · Proof coverage | J15"),
                         ("| Q12, Q14 · Trust paths | J17, Q12, Q14 |", "| Q12, Q14 · Trust paths | Q14, Q12 |"),
                         ("**S4.3 ·", "**S3.4 ·"), ("Q01–Q04", "Q1–Q04"), ("| A8, A13 ·", "| A8, A99 ·"),
                         ("[ADR 0015](docs/decisions/0015-", "[ADR 0025](docs/decisions/0015-")):
            with self.subTest(old=old, replacement=new):
                self.assertIn(old, self.roadmap)
                with self.assertRaises(ValueError):
                    self.index(roadmap=self.roadmap.replace(old, new))

    def test_duplicate_or_missing_structured_rows(self):
        for start in ("| H5 ·", "| J · Proof coverage |", "| `A2` |", "4. **S4.4 ·"):
            row, = [line for line in self.roadmap.splitlines() if line.startswith(start)]
            for copy in ("", row + "\n" + row):
                with self.subTest(start=start, copy=bool(copy)), self.assertRaises(ValueError):
                    self.index(roadmap=self.roadmap.replace(row, copy))
        with self.assertRaises(ValueError):
            self.index(roadmap=self.roadmap + "\n" + row + "\n")

    def test_scoped_references_and_sparse_future_numbers(self):
        row, = [line for line in self.roadmap.splitlines() if line.startswith("| `X8` |")]
        future = row.replace("`X8`", "`X18`").replace("Research publication", "Hypothesis testing")
        extended = self.index(roadmap=self.roadmap.replace(row, row + "\n" + future))
        self.assertIn("X18", extended["milestones"])
        with self.assertRaises(ValueError):
            self.index(roadmap=self.roadmap + "\n" + future + "\n")
        page = repository.ROOT / "docs/decisions/0087-test.md"
        text = "C17 R8 S9.1 Q22 historical examples.\n> **Current cross-reference.** credit.M0.D, credit.R0.B, “V1”, v3."
        identifiers.check_decisions({page: text}, extended)
        with self.assertRaises(ValueError):
            identifiers.check_decisions({page: text + " X77"}, extended)
        with self.assertRaises(ValueError):
            identifiers.check_decisions({page: text, page.with_name("0087-other.md"): text}, extended)
        claims = deepcopy(self.claims)
        claims["profiles"]["X0"] = claims["profiles"].pop("R0")
        with self.assertRaises(ValueError):
            self.index(claims=claims)

    def test_gate_version_confusion_and_conflicting_bindings(self):
        row = "| V2 | Coverage |"
        for change in ("", row + "\n" + row, "| V1 | Coverage |", "| Q02 | Coverage |",
                       "| V2 | Recovery |", "| v2 | Coverage |", "| V02 | Coverage |"):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.index(policy=self.policy.replace(row, change))
        with self.assertRaises(ValueError):
            self.index(policy=self.policy + "\n" + row)

    def test_rebalanced_equal_total_and_duplicate_effort_purpose(self):
        wrong = self.roadmap.replace("30% | 6 |", "25% | 5 |").replace("20% | 4 |", "25% | 5 |")
        for changed in (wrong, self.roadmap.replace("| W2 | End-to-end", "| W2 | Rust"),
                        self.roadmap.replace("| W2 | End-to-end", "| W1 | End-to-end")):
            with self.assertRaises(ValueError):
                self.index(roadmap=changed)


class HistoricalRecords(unittest.TestCase):
    def test_v1_release_record_bytes_and_stale_policy(self):
        # Archived a1f91661 inventory. Replay the synthetic fixture under its own pin.
        old = "2e2834b3271c22fbc607123bd5b95d4bd751a0e6309bc13565c4e87bdd026c6f"
        current, labels = release_coverage.inventory()
        with patch.object(release_coverage, "inventory", return_value=(old, labels)):
            plan, observations = example()
        self.assertEqual(observations["plan"], "46d444e681139e59c37ba13ac703413b581e44a3a8d081dd4f8cf51f9db6bc30")
        self.assertEqual(sha256(evidence.canonical(observations)).hexdigest(),
                         "ef46b0aabec44d52086de49ea3a43e840f53503381f94dbeb906d69b09fd2eda")
        controls = release_coverage.requirements(plan, old, labels)
        replay = release_coverage.project(controls, labels, observations, observations["plan"])
        self.assertEqual(replay["expected"], replay["observed"])
        self.assertEqual(len(replay["observed"]), 56)
        with self.assertRaisesRegex(ValueError, "stale"):
            release_coverage.requirements(plan, current, labels)
        bad = deepcopy(observations)
        bad["rows"][0]["label"] = "V1"
        with self.assertRaises(ValueError):
            release_coverage.project(controls, labels, bad, observations["plan"])

    @staticmethod
    def lines(primary, secondary):
        return [f"Primary effort {primary}", f"Secondary effort {secondary}", "Active engineering seconds 6"]

    def test_complete_historical_and_work_tuples(self):
        times = dict(implementation_start=10, author_handoff=20)
        pairs = dict(zip("ABCDEFG", ("W1", "W2", "W3", "W4", "W5", "W6", "W7"), strict=True))
        for first, primary in pairs.items():
            for other, tag in pairs.items():
                second, secondary = (other, tag) if other != first else ("none", "none")
                expected = dict(primary=primary, secondary=[] if secondary == "none" else [tag], seconds=6)
                for labels in ((first, second), (primary, secondary)):
                    self.assertEqual(pipeline_timing.parse_effort(self.lines(*labels), times), expected)
        for mixed in (("A", "W1"), ("A", "W2"), ("W1", "B"), ("W1", "W2,D"), ("W1", "W1"),
                      ("W1", "W2,W2"), ("W01", "none"), ("W8", "none"), ("A1", "none")):
            with self.subTest(labels=mixed), self.assertRaises(ValueError):
                pipeline_timing.parse_effort(self.lines(*mixed), times)

    def test_v1_rollback_v2_semantics_and_raw_capture_identity(self):
        data, history = make_capture()
        archived = deepcopy(data)
        baseline = benchmark.comparable(observe(data, history))
        self.assertEqual(sha256(baseline.encode()).hexdigest(),
                         "9b9edca01727f2b9bd29f75485fb85c5865cb15c52714dbc288a3bfdd2acf608")
        item = data["pipeline"]["timings"][0]
        item["effort"] = self.lines("W1", "W2,W4")
        with self.assertRaises(ValueError):
            observe(data, history)
        data["pipeline"]["format"] = pipeline.WORK_CAPTURE
        current = observe(data, history)
        self.assertEqual(current["format"], pipeline.WORK_REPORT)
        item["effort"] = self.lines("A", "B,D")
        original = deepcopy(data)
        migrated = observe(data, history)
        self.assertEqual(data, original)
        self.assertEqual(migrated["effort"], current["effort"])
        self.assertNotEqual(migrated["snapshot_sha256"], current["snapshot_sha256"])
        self.assertEqual(migrated["effort"]["categories"]["W1"]["measured_seconds"], 6)
        for key in ("W2", "W4"):
            row = migrated["effort"]["categories"][key]
            self.assertIsNone(row["measured_seconds"])
            self.assertEqual(row["secondary_mentions"], 1)
        self.assertEqual(benchmark.comparable(observe(archived, history)), baseline)
