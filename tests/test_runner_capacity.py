"""Public CI capture controls. No network, runs or runner access required."""

from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from datetime import datetime, timedelta
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import runner_capacity as capacity  # noqa: E402

API = "https://api.github.com/repos/linura-org/linura-verify/actions"
CHECKOUT = "Run actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1"
STEPS = ("Set up job", CHECKOUT, "Check revision and provision the pinned compilers",
         "Run the full check without network access as the runner", "Post " + CHECKOUT, "Complete job")


def stamp(seconds):
    # Cross a day boundary.
    return (datetime(2026, 12, 30, 23, 59, 40) + timedelta(seconds=seconds)).isoformat() + "Z"


def entry(number, origin, intervals):
    pr = len(intervals) == 2
    branch = "test/feature" if pr else "main"
    pin = dict(id=1000 + number, attempt=1, event="pull_request" if pr else "push", sha=f"{number:040x}")
    repo = dict(id=1514908880, full_name="linura-org/linura-verify", private=False)
    url = f"{API}/runs/{pin['id']}"
    run = dict(id=pin["id"], run_number=number, event=pin["event"], run_attempt=1, head_branch=branch,
               head_sha=pin["sha"], head_commit=dict(id=pin["sha"]), repository=repo, head_repository=dict(repo),
               name="CI", workflow_id=471413012, path=".github/workflows/ci.yml", url=url,
               created_at=stamp(origin), run_started_at=stamp(origin), updated_at=stamp(90),
               status="completed", conclusion="success")
    jobs = []
    roles = ("head", "merge") if pr else ("revision",)
    for role, (queued, start, end) in zip(roles, intervals, strict=True):
        job_id = number * 10 + len(jobs)
        steps = [dict(number=i, name=name, status="completed", conclusion="success",
                      started_at=stamp(start if i <= 4 else end), completed_at=stamp(start if i < 4 else end))
                 for i, name in zip((1, 2, 3, 4, 8, 9), STEPS, strict=True)]
        jobs.append(dict(id=job_id, run_id=pin["id"], run_attempt=1, run_url=url, url=f"{API}/jobs/{job_id}",
                         head_sha=pin["sha"], head_branch=branch, workflow_name="CI", name=f"Repository checks ({role})",
                         runner_id=500 + job_id, runner_group_id=0, runner_group_name="GitHub Actions",
                         labels=["ubuntu-24.04"], created_at=stamp(queued), started_at=stamp(start),
                         completed_at=stamp(end), status="completed", conclusion="success", steps=steps))
    return dict(expected=pin, run=run, jobs=dict(total_count=len(jobs), jobs=jobs))


def capture(*entries):
    return dict(format="linura-verify.runner-capture/v1", runs=list(entries))


def pr():
    return entry(1, 0, [(16, 18, 27), (16, 17, 28)])


def push():
    return entry(2, 10, [(15, 16, 22)])


class Capacity(unittest.TestCase):
    def test_overlap_uses_wall_time_once_and_preserves_service_per_job(self):
        data = capture(push(), pr())
        before = deepcopy(data)
        report = capacity.summarize(data)
        self.assertEqual(data, before)
        self.assertTrue(report["diagnostic_only"])
        self.assertEqual(report["observed"], dict(window_s=28, peak_jobs=3, busy_s=12, service_job_s=26,
                         wait_job_s=4, seconds_by_active_jobs={"0": 16, "1": 2, "2": 6, "3": 4}))
        first, second = report["runs"]
        self.assertEqual((first["first_creation_s"], first["first_start_s"], first["completion_s"]), (16, 17, 28))
        self.assertEqual(second["completion_s"], 12)
        self.assertEqual([j["role"] for j in first["jobs"]], ["head", "merge"])
        self.assertEqual(report["by_role"]["head"]["service_s"], dict(median=9, p95=None))
        self.assertEqual(report["by_role"]["merge"]["wait_s"]["median"], 1)
        data["runs"].reverse()
        data["runs"][0]["jobs"]["jobs"].reverse()
        self.assertEqual(capacity.summarize(data), report)

    def test_same_second_release_before_start_idle_and_runner_reuse(self):
        a = entry(1, 0, [(0, 0, 5)])
        for start in (5, 8, 4):
            b = entry(2, 0, [(1, start, 10)])
            b["jobs"]["jobs"][0]["runner_id"] = a["jobs"]["jobs"][0]["runner_id"]
            if start == 4:
                with self.assertRaisesRegex(ValueError, "overlapping"):
                    capacity.summarize(capture(a, b))
            else:
                observed = capacity.summarize(capture(a, b))["observed"]
                self.assertEqual(observed["peak_jobs"], 1)
                self.assertEqual(observed["busy_s"], 15 - start)

    def test_tail_requires_twenty_observations_in_the_same_role(self):
        items = [entry(i, 0, [(0, i, 50)]) for i in range(1, 21)]
        for size in (19, 20):
            report = capacity.summarize(capture(*items[:size], entry(21, 0, [(0, 0, 5), (0, 1, 6)])))
            self.assertEqual(report["by_role"]["revision"]["wait_s"]["p95"], 19 if size == 20 else None)
            self.assertIsNone(report["by_role"]["head"]["wait_s"]["p95"])

    def test_rerun_origin_and_attempt_mixing(self):
        item = pr()
        item["expected"]["attempt"] = 2
        item["run"].update(run_attempt=2, run_started_at=stamp(14))
        for job in item["jobs"]["jobs"]:
            with self.assertRaises(ValueError):
                capacity.summarize(capture(item))
            job["run_attempt"] = 2
        row = capacity.summarize(capture(item))["runs"][0]
        self.assertEqual((row["origin"], row["first_creation_s"], row["completion_s"]), (stamp(14), 2, 14))
        with self.assertRaises(ValueError):
            capacity.summarize(capture(item, pr()))

    def test_selected_identity_scope_and_green_status(self):
        item = pr()
        run, page = item["run"], item["jobs"]
        job = page["jobs"][0]
        cases = [
            (item["expected"], dict(attempt=True, id=1002, event="push", sha="a"*40, extra=True)),
            (run, dict(path="other", name="Other", workflow_id=1, url="other", status="in_progress",
                       conclusion="cancelled", run_number=True, head_branch="main", head_commit=None,
                       event="workflow_dispatch", head_sha="0"*40, run_attempt=True, id=1002)),
            (run["repository"], dict(id=1, full_name="other/repo", private=0)),
            (run["head_repository"], dict(id=1, full_name="fork/repo", private=True)),
            (page, dict(total_count=1, jobs=[job])),
            (job, dict(id=11, run_id=1002, url="wrong", run_url="wrong", head_sha="a"*40, head_branch="main",
                       name="Repository checks (merge)", workflow_name="Other", status="queued", conclusion="failure",
                       run_attempt=True, labels=["self-hosted", "ubuntu-24.04"], runner_id=True, runner_group_id=False,
                       runner_group_name="Larger runners", steps=[])),
        ]
        for row, changes in cases:
            for field, value in changes.items():
                with self.subTest(field=field, value=value):
                    old = dict(row)
                    row[field] = value
                    with self.assertRaises(ValueError):
                        capacity.summarize(capture(item))
                    row.clear()
                    row.update(old)
        for key in ("run", "jobs", "expected"):
            with self.assertRaises(ValueError):
                capacity.summarize(capture({k: v for k, v in item.items() if k != key}))

    def test_job_inventory_across_records(self):
        for bad in (None, {}, capture(), capture(push(), push()), capture(*([pr()] * (capacity.MAX_RUNS + 1)))):
            with self.assertRaises(ValueError):
                capacity.summarize(bad)
        for change in (dict(total_count=True), dict(jobs=[None]), dict(jobs=[])):
            item = push()
            item["jobs"].update(change)
            with self.assertRaises(ValueError):
                capacity.summarize(capture(item))
        for change in (dict(name="Repository checks (head)"), dict(id=10, url=f"{API}/jobs/10")):
            item = push()
            item["jobs"]["jobs"][0].update(change)
            with self.assertRaises(ValueError):
                capacity.summarize(capture(pr(), item))

    def test_attempt_job_step_chronology_and_gate_scope(self):
        item = pr()
        run = item["run"]
        job = item["jobs"]["jobs"][0]
        steps = job["steps"]
        for row, key, values in ((run, "updated_at", [stamp(27), None]), (run, "run_started_at", [stamp(17), stamp(-1)]),
                                 (job, "created_at", [stamp(-1), stamp(19)]), (job, "started_at", [None, stamp(27)]),
                                 (job, "completed_at", ["2026-02-29T00:00:00Z", stamp(27)[:-1], stamp(27) + "x"]),
                                 (steps[3], "conclusion", ["skipped", "failure", None]),
                                 (steps[3], "name", ["Other step", STEPS[2]]), (steps[3], "number", [3, True]),
                                 (steps[3], "started_at", [stamp(17)]), (steps[3], "completed_at", [stamp(28)])):
            original = row[key]
            for value in values:
                with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                    row[key] = value
                    capacity.summarize(capture(item))
            row[key] = original
        steps.insert(4, dict(number=5, name="Publish freshly compiled diagnostic bytes only after main passes",
                             status="completed", conclusion="skipped"))
        capacity.summarize(capture(item))
        steps[4]["conclusion"] = "failure"
        with self.assertRaises(ValueError):
            capacity.summarize(capture(item))
        steps[4]["conclusion"] = "skipped"
        steps.pop(3)
        with self.assertRaises(ValueError):
            capacity.summarize(capture(item))

    def test_bounded_cli_real_shape_and_private_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "capture.json"
            data = capture(push(), pr())
            data["runs"][0]["run"]["actor"] = dict(login="private")
            raw = json.dumps(data).encode()
            path.write_bytes(raw)
            cmd = [sys.executable, "-I", "-B", capacity.__file__, str(path)]
            result = subprocess.run(cmd, check=True, capture_output=True, cwd=tmp, timeout=15)
            self.assertEqual(json.loads(result.stdout), capacity.summarize(capture(push(), pr())))
            self.assertNotIn(b"private", result.stdout + result.stderr)
            for value in (b'"private","login":"private"', b'NaN', b'1.0', b"["*25+b"]"*25, b'"'+b"x"*65537+b'"'):
                path.write_bytes(raw.replace(b'"private"', value))
                self.invalid([str(path)])
            for value in (b"\xff", b"{}", raw + b" "*capacity.MAX_BYTES):
                path.write_bytes(value)
                self.invalid([str(path)])
            path.unlink()
            path.symlink_to(capacity.__file__)
            self.invalid([str(path)])
            self.invalid([tmp])
            self.invalid([])

    def invalid(self, argv):
        with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
            self.assertEqual(capacity.main(argv), 2)
        self.assertEqual(out.getvalue(), "")
        self.assertNotIn("private", err.getvalue())
