"""S4 release-gate composition remains fail-closed and diagnostic."""

from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import release_guard  # noqa: E402


REV = "a" * 40
SOURCE = "b" * 64
INVENTORY = "c" * 64


def record():
    return {
        "format": release_guard.FORMAT, "revision": REV, "source": SOURCE, "inventory": INVENTORY,
        "gates": {gate: "pending" for gate in release_guard.GATES},
        "scopes": [{"scope": "d" * 64, "coverage": "INCONCLUSIVE", "gaps": 2}],
        "platform": [{"scope": "d" * 64, "target_report": "e" * 64, "action": "simulate", "withdrawn": True}],
        "unrelated": {"before": [{"profile": "R0", "subject": "f" * 64, "decision": "1" * 64}],
                      "after": [{"profile": "R0", "subject": "f" * 64, "decision": "1" * 64}]},
    }


class ReleaseGuard(unittest.TestCase):
    def test_complete_snapshot_stays_inconclusive(self):
        result = release_guard.inspect(record(), expected_revision=REV, expected_source=SOURCE, expected_inventory=INVENTORY)
        self.assertEqual((result["ready"], result["qualification"], result["gaps"]), (False, "INCONCLUSIVE", []))
        self.assertTrue(result["diagnostic_only"])

    def test_missing_gate_and_changed_withdrawal_cannot_pass(self):
        for change in (lambda r: r["gates"].pop(release_guard.GATES[0]),
                       lambda r: r["gates"].__setitem__(release_guard.GATES[0], "passed"),
                       lambda r: r["platform"].__setitem__(0, dict(r["platform"][0], action="observe", withdrawn=True))):
            candidate = record()
            change(candidate)
            with self.assertRaises(ValueError):
                release_guard.decode(release_guard.canonical(candidate))

    def test_unrelated_profile_change_is_reported(self):
        candidate = record()
        candidate["unrelated"]["after"][0]["decision"] = "2" * 64
        result = release_guard.inspect(candidate, expected_revision=REV, expected_source=SOURCE, expected_inventory=INVENTORY)
        self.assertEqual(result["gaps"][0]["field"], "unrelated")

    def test_cli_uses_real_repository_source_and_rejects_bad_record(self):
        source = ROOT / "lean" / "F6.lean"
        if not source.is_file():
            self.skipTest("repository fixture unavailable in local scheduled checkout")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "snapshot.json"
            candidate = record()
            candidate["source"] = release_guard.digest(source.read_bytes())
            path.write_bytes(release_guard.canonical(candidate))
            command = [sys.executable, "-I", "-B", str(ROOT / "tools/release_guard.py"), str(path),
                       "--revision", REV, "--source", str(source), "--inventory", INVENTORY]
            good = subprocess.run(command, capture_output=True, timeout=15)
            self.assertEqual(good.returncode, 5)
            self.assertIn(b'"ready":false', good.stdout)
            path.write_bytes(b"{}\n")
            bad = subprocess.run(command, capture_output=True, timeout=15)
            self.assertNotEqual(bad.returncode, 5)


if __name__ == "__main__":
    unittest.main()
