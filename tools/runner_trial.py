"""One fixed serial vs parallel experiment on a trusted main revision."""

import json
from pathlib import Path
import re
import sys
import unittest

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools import runner_capacity as capacity  # noqa: E402
from tools.repository import ROOT, require  # noqa: E402
from tools.runner_capacity import instant, matches, positive, seconds  # noqa: E402

WORKFLOW = "Standard runner trial"
PATH = ".github/workflows/runner-trial.yml"
REPORT_JOB = "Compare rounds"
PASSES = 2
SHARDS = {
    "models": {"test_interface": 28, "test_scaling": 6, "test_workgroup": 7},
    "policy": {"test_storage": 13, "test_trust": 18, "test_trust_paths": 14},
}


def work(shard):
    require(shard in SHARDS, "unknown trial shard")
    suite = unittest.TestSuite()
    for _ in range(PASSES):
        for module, count in SHARDS[shard].items():
            tests = unittest.TestLoader().discover(str(ROOT / "tests"), pattern=module + ".py")
            require(tests.countTestCases() == count, "trial test inventory changed")
            suite.addTests(tests)
    result = unittest.TextTestRunner().run(suite)
    require(result.wasSuccessful() and not result.skipped and not result.expectedFailures
            and result.testsRun == PASSES * sum(SHARDS[shard].values()), "incomplete trial work")


def measure(jobs, label, created, ready, latest):
    rows = []
    for shard in SHARDS:
        job = jobs[f"{label} ({shard})"]
        require(matches(job, status="completed", conclusion="success"), "unsuccessful trial job")
        queued, start, end = (instant(job.get(k)) for k in ("created_at", "started_at", "completed_at"))
        # A job record can exist before its dependencies have finished.
        require(created <= queued <= start < end <= latest and ready <= start, "inconsistent round times")
        steps = job.get("steps")
        names = ("Set up job", "Check main revision", capacity.CHECKOUT, f"Run {shard} tests",
                 "Post " + capacity.CHECKOUT, "Complete job")
        capacity.check_steps(steps, start, end, names=names)
        require(len(steps) == len(names), "unexpected trial step")
        test = steps[3]
        duration = seconds(instant(test["started_at"]), instant(test["completed_at"]))
        require(duration > 0, "missing measured test interval")
        rows.append(dict(shard=shard, id=job["id"], runner_id=job["runner_id"],
                         created_at=job["created_at"], started_at=job["started_at"], completed_at=job["completed_at"],
                         wait_s=seconds(queued, start), eligible_wait_s=seconds(max(queued, ready), start),
                         service_s=seconds(start, end), tests_s=duration,
                         tests_started_at=test["started_at"], tests_completed_at=test["completed_at"]))
    stats = capacity.occupancy(ready.isoformat() + "Z", rows)
    overlap = seconds(max(instant(row["tests_started_at"]) for row in rows),
                      min(instant(row["tests_completed_at"]) for row in rows))
    return dict(**stats, jobs=rows, test_overlap_s=max(0, overlap),
                eligible_wait_job_s=sum(row["eligible_wait_s"] for row in rows))


def compare(run, page, run_id, sha):
    """Report from service metadata only. The report job itself must still be running."""
    require(positive(run_id) and type(sha) is str and re.fullmatch("[0-9a-f]{40}", sha)
            and sha != "0"*40, "invalid trial pin")
    require(matches(run, id=run_id, run_attempt=1, name=WORKFLOW, path=PATH, event="workflow_dispatch",
                    head_branch="main", head_sha=sha, status="in_progress", conclusion=None,
                    url=f"{capacity.API}/runs/{run_id}")
            and positive(run.get("workflow_id")) and matches(run.get("head_commit"), id=sha), "wrong trial")
    capacity.check_repository(run)
    pin = dict(id=run_id, sha=sha, attempt=1)
    names = {f"{label} ({shard})" for label in ("Serial", "Parallel") for shard in SHARDS} | {REPORT_JOB}
    require(matches(page, total_count=len(names)) and type(page.get("jobs")) is list
            and len(page["jobs"]) == len(names), "partial trial export")
    jobs = {}
    for job in page["jobs"]:
        capacity.check_runner(job, pin, "main", WORKFLOW)
        require(type(job.get("name")) is str and job["name"] in names, "unexpected trial job")
        names.remove(job["name"])
        jobs[job["name"]] = job
    require(len({job["id"] for job in jobs.values()}) == len(jobs), "duplicate job ID")
    report = jobs[REPORT_JOB]
    require(matches(report, status="in_progress", conclusion=None, completed_at=None), "stale report")
    created = instant(run.get("created_at"))
    start = instant(run.get("run_started_at"))
    end = instant(report.get("started_at"))
    require(created <= start <= end and created <= instant(report.get("created_at")) <= end,
            "invalid trial timestamps")
    serial = measure(jobs, "Serial", created, start, end)
    require(serial["peak_jobs"] == 1, "overlapping serial jobs")
    boundary = max(instant(row["completed_at"]) for row in serial["jobs"])
    parallel = measure(jobs, "Parallel", created, boundary, end)
    return dict(format="linura-verify.runner-trial/v1", diagnostic_only=True, run_id=run_id, attempt=1,
                repository=capacity.REPO, sha=sha, workload=SHARDS, passes=PASSES, serial=serial, parallel=parallel,
                parallel_minus_serial_s=parallel["window_s"] - serial["window_s"],
                parallel_minus_serial_job_s=parallel["service_job_s"] - serial["service_job_s"])


def main(argv):
    try:
        if len(argv) == 2 and argv[0] == "work":
            work(argv[1])
        else:
            require(len(argv) == 4 and argv[0] == "report" and re.fullmatch("[1-9][0-9]{0,18}", argv[1]),
                    "invalid trial invocation")
            directory = Path(argv[3])
            run = capacity.read_export(directory / "run.json")
            page = capacity.read_export(directory / "jobs.json")
            print(json.dumps(compare(run, page, int(argv[1]), argv[2]), sort_keys=True))
    except (ValueError, OSError, RuntimeError):
        print("Invalid or incomplete standard runner trial", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
