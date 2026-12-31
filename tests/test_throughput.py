"""First-parent inventory and full-window controls using synthetic service projections."""

from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import native, throughput as t  # noqa: E402

ORIGIN = t.stamp("2026-12-30T05:10:26Z")


def when(delta):
    return t.utc(ORIGIN + delta)


def oid(number):
    return f"{number:040x}"


def fixture(times=(0, 100, 200, t.DAY)):
    pulls, runs, history = [], [], []
    for n, landed in enumerate(times, 1):
        parent, sha, head = oid(n), oid(n + 1), oid(1000 + n)
        branch = f"feature/{n}"
        pulls.append(dict(number=n, created_at=when(landed-60), merged_at=when(landed),
                          state="closed", draft=False, head=head, merge_commit_sha=sha, branch=branch, base=parent))
        history.append([str(ORIGIN + landed - 1), sha, parent])
        for pr in (True, False):
            created = landed - 30 if pr else landed + 1
            runs.append(dict(id=2*n-int(pr), status="completed", conclusion="success", run_attempt=1,
                             event="pull_request" if pr else "push", head_branch=branch if pr else "main",
                             head_sha=head if pr else sha, created_at=when(created), run_started_at=when(created),
                             updated_at=when(created + 20), pull_requests=[]))
    data = dict(repo=dict(id=1514908880, full_name="linura-org/linura-verify", private=False, default_branch="main"),
                branches=[dict(name="main", sha=sha)], pulls=pulls, runs=runs,
                workflows=[dict(id=471413012, path=".github/workflows/ci.yml", state="active")])
    return data, history[::-1]


def result(data, history):
    return t.summarize(data, oid(5), when(t.DAY), 1, history)["windows"][0]


class Throughput(unittest.TestCase):
    def test_exact_utc_window_with_no_future_credit(self):
        data, history = fixture()
        w = result(data, history)
        self.assertEqual((w["start_exclusive"], w["end_inclusive"]), (when(0), when(t.DAY)))
        self.assertEqual([row["number"] for row in w["rows"]], [2, 3, 4])
        self.assertEqual((w["landings"], w["run_confirmed"], w["guarded"]), (3, 2, 2))
        self.assertEqual(w["outcomes"]["main"], {"success": 2, "after_cutoff": 1})
        self.assertEqual(w["seconds"]["pr_ci"], {"median": 20, "p95": None, "count": 3})
        self.assertEqual(w["seconds"]["open_to_main"]["median"], 81)
        self.assertEqual(w["seconds"]["merge_interval"]["count"], 2)
        data["pulls"].reverse()
        data["runs"].reverse()
        self.assertEqual(result(data, history), w)
        self.assertNotIn("tools/throughput.py", native.CONSUMER_INPUTS)

    def test_two_days_earliest_predecessor_idle_window_and_target_accounting(self):
        data, history = fixture((-t.DAY, 100, 200, t.DAY))
        report = t.summarize(data, oid(5), when(t.DAY), 2, history)
        self.assertTrue(report["diagnostic_only"])
        first, second = report["windows"]
        self.assertEqual(first["landings"], 0)
        self.assertEqual(first["seconds"]["pr_ci"], dict(count=0, median=None, p95=None))
        self.assertEqual(second["landings"], 3)
        self.assertEqual([target["required_mean_interval_s"] for target in report["targets"]], [864, 576, 432])
        data, history = fixture([-t.DAY, 0] + [40 + 60*i for i in range(100)] + [t.DAY])
        data["runs"][3]["updated_at"] = when(42)
        report = t.summarize(data, oid(104), when(t.DAY), 2, history)
        self.assertEqual([day["landings"] for day in report["windows"]], [1, 101])
        self.assertEqual([item["windows_reaching_guarded_count"] for item in report["targets"]], [0, 0, 0])
        self.assertEqual(report["windows"][1]["seconds"]["pr_ci"]["p95"], 20)
        data["runs"][3]["updated_at"] = when(9)
        report = t.summarize(data, oid(104), when(t.DAY), 2, history)
        self.assertEqual([item["windows_reaching_guarded_count"] for item in report["targets"]], [1, 0, 0])

    def test_cancelled_and_overtaken_push_and_first_guard(self):
        data, history = fixture()
        runs = data["runs"]
        runs[1]["conclusion"] = "cancelled"  # preceding push, outside the denominator
        rows = result(data, history)["rows"]
        self.assertEqual(rows[0]["preceding_main"], "cancelled")
        self.assertFalse(rows[0]["guarded"])
        runs[1]["conclusion"] = "success"
        for finish, reason in ((199, "success"), (200, "same_second"), (201, "unfinished")):
            runs[3]["updated_at"] = when(finish)
            w = result(data, history)
            self.assertEqual(w["overtaken_successes"], int(finish > 200))
            self.assertEqual(w["rows"][1]["preceding_main"], reason)
            self.assertEqual(w["guarded"], 2 if finish < 200 else 0)
        runs[3]["conclusion"] = "cancelled"
        w = result(data, history)
        self.assertEqual(w["run_confirmed"], 1)
        self.assertEqual(w["outcomes"]["main"]["cancelled"], 1)
        self.assertEqual(w["overtaken_successes"], 0)

    def test_older_base_field_is_distinct_from_run_conclusion(self):
        data, history = fixture()
        data["pulls"][1]["base"] = oid(1)
        w = result(data, history)
        self.assertEqual((w["reported_base_mismatches"], w["run_confirmed"], w["guarded"]), (1, 2, 1))
        self.assertEqual(w["rows"][0]["pr"], "success")
        data["pulls"][1]["base"] = oid(2)
        data["runs"][2]["pull_requests"] = [dict(number=2, base=oid(1), head=oid(1002))]
        w = result(data, history)
        self.assertEqual((w["reported_base_mismatches"], w["run_confirmed"], w["guarded"]), (1, 2, 1))

    def test_later_base_metadata_cannot_rescue_a_run_before_parent_landed(self):
        data, history = fixture()
        data["pulls"][2]["created_at"] = when(40)
        for start in (90, 100, 101):
            data["runs"][4].update(created_at=when(start), run_started_at=when(start), updated_at=when(start+5))
            row = result(data, history)["rows"][1]
            self.assertTrue(row["base_matches"] and row["run_confirmed"])
            self.assertEqual(row["guarded"], start > 100)

    def test_newer_wrong_head_duplicate_time_retry_missing_and_stale(self):
        data, history = fixture()
        runs = data["runs"]
        for changes, reason in ((dict(created_at=when(71), run_started_at=when(71), head_sha=oid(99)), "stale"),
                                (dict(created_at=when(71), run_started_at=when(71), conclusion="failure"), "failure"),
                                ({}, "ambiguous")):
            runs.append(dict(runs[2], id=80, **changes))
            self.assertEqual(result(data, history)["rows"][0]["pr"], reason)
            runs.pop()
        runs[2]["pull_requests"] = [dict(number=99, base=oid(2), head=oid(1002))]
        self.assertEqual(result(data, history)["rows"][0]["pr"], "unlinked")
        runs[3]["run_attempt"] = 2
        self.assertEqual(result(data, history)["rows"][0]["main"], "retry")
        runs.append(dict(runs[3], id=80))
        self.assertEqual(result(data, history)["rows"][0]["main"], "ambiguous")
        runs.pop()
        runs.pop(3)
        self.assertEqual(result(data, history)["rows"][0]["main"], "missing")

    def test_late_retry_of_older_run_cannot_hide_behind_initial_creation_time(self):
        data, history = fixture()
        pr = data["runs"][2]
        retry = dict(pr, id=80, run_attempt=2, created_at=when(50), run_started_at=when(91),
                     updated_at=when(98), conclusion="failure")
        data["runs"].append(retry)
        for conclusion in ("success", "failure"):
            retry["conclusion"] = conclusion
            row = result(data, history)["rows"][0]
            self.assertEqual(row["pr"], "retry")
            self.assertFalse(row["run_confirmed"])
            self.assertFalse(row["guarded"])
        retry.update(run_started_at=when(60), updated_at=when(70))
        self.assertEqual(result(data, history)["rows"][0]["pr"], "retry")
        retry["updated_at"] = when(69)
        self.assertTrue(result(data, history)["rows"][0]["guarded"])
        retry.update(head_sha=oid(90), updated_at=when(98))
        self.assertTrue(result(data, history)["rows"][0]["guarded"])

    def test_explicit_link_can_contradict_branch_match_without_double_counting(self):
        data, history = fixture()
        pr = data["runs"][2]
        pr["pull_requests"] = [dict(number=2, base=oid(2), head=oid(1002))]
        self.assertTrue(result(data, history)["rows"][0]["guarded"])
        later = dict(pr, id=80, head_branch="other", created_at=when(71), run_started_at=when(72),
                     updated_at=when(98))
        data["runs"].append(later)
        for conclusion in ("success", "failure"):
            later["conclusion"] = conclusion
            row = result(data, history)["rows"][0]
            self.assertEqual(row["pr"], "unlinked")
            self.assertFalse(row["run_confirmed"])
        later["pull_requests"] = []
        self.assertTrue(result(data, history)["rows"][0]["guarded"])

    def test_overtaking_needs_an_eligible_push_and_a_tie_needs_a_conclusion(self):
        data, history = fixture()
        push = data["runs"][3]
        push.update(status="in_progress", conclusion=None, updated_at=when(200))
        row = result(data, history)["rows"][0]
        self.assertTrue(row["overtaken"])
        self.assertFalse(row["tied"])
        push.update(status="completed", conclusion="success")
        row = result(data, history)["rows"][0]
        self.assertFalse(row["overtaken"])
        self.assertTrue(row["tied"])
        push["updated_at"] = when(201)
        for changes in (dict(created_at=when(99)), dict(run_attempt=2)):
            with patch.dict(push, changes):
                row = result(data, history)["rows"][0]
                self.assertFalse(row["overtaken"])
                self.assertFalse(row["tied"])

    def test_missing_landing_unmapped_parent_shallow_history_and_extra_push(self):
        data, history = fixture()
        for bad in (history[:-1], history[1:], history[:1] + history[2:], history[::-1],
                    [[str(ORIGIN), oid(5), oid(4)]] + history[1:], [history[0]+[oid(8)]] + history[1:]):
            with self.assertRaises(ValueError):
                result(data, bad)
        for i in range(4):
            fewer = deepcopy(data)
            del fewer["pulls"][i]
            with self.assertRaises(ValueError):
                result(fewer, history)
        data["pulls"].append(dict(data["pulls"][2], number=9, merge_commit_sha=oid(90)))
        with self.assertRaises(ValueError):
            result(data, history)
        data["pulls"].pop()
        data["runs"].append(dict(data["runs"][3], id=80, head_sha=oid(80)))
        with self.assertRaises(ValueError):
            result(data, history)

    def test_wrong_identity_type_time_and_cutoff(self):
        data, history = fixture()
        for row, changes in ((data["repo"], dict(private=0, id=1, full_name="other/repo")),
                             (data["branches"][0], dict(sha=oid(80))),
                             (data["workflows"][0], dict(id=1, path="other", state="inactive")),
                             (data["pulls"][0], dict(number=True, merged_at=None, head="abc", draft=0)),
                             (data["runs"][0], dict(id=True, run_attempt=True, workflow_id=7, conclusion="",
                                                   created_at=when(4), updated_at="2026-02-29T00:00:00Z"))):
            for key, value in changes.items():
                with self.subTest(key=key), patch.dict(row, {key: value}), self.assertRaises(ValueError):
                    result(data, history)
        for days in (0, 8, True):
            with self.assertRaises(ValueError):
                t.summarize(data, oid(5), when(t.DAY), days, history)
        data["runs"].pop()
        with self.assertRaisesRegex(ValueError, "ends before"):
            result(data, history)

    def test_bounded_cli_snapshot_no_raw_data_or_summary_on_failure(self):
        data, history = fixture()
        with tempfile.TemporaryDirectory() as tmp, patch.object(t, "history", return_value=history):
            args = [oid(5), when(t.DAY), "1", tmp]
            data["pulls"][0]["title"] = "personal text"
            for key, value in data.items():
                (Path(tmp) / (key+".json")).write_text(json.dumps(value), encoding="utf-8")
            with redirect_stdout(StringIO()) as out:
                self.assertEqual(t.main(args), 0)
            self.assertNotIn("personal text", out.getvalue())
            self.assertEqual(json.loads(out.getvalue())["windows"][0], result(data, history))
            with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()):
                with patch.object(t, "load", side_effect=[data, dict(data, pulls=[])]):
                    self.assertEqual(t.main(args), 2)
                for bad in (b'{"id":1,"id":2}', b'[]', b'['*20+b']'*20, b'\xff'):
                    (Path(tmp) / "repo.json").write_bytes(bad)
                    self.assertEqual(t.main(args), 2)
                self.assertEqual(t.main([]), 2)
            self.assertEqual(out.getvalue(), "")
