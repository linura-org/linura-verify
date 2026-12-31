"""Offline diagnostic for selected successful CI jobs on public standard runners."""

from collections import Counter
from datetime import datetime
import json
from pathlib import Path
import re
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools import repository, storage  # noqa: E402
from tools.benchmark import distribution  # noqa: E402
from tools.repository import require  # noqa: E402

CAPTURE = "linura-verify.runner-capture/v1"
REPORT = "linura-verify.runner-capacity/v1"
REPO = "linura-org/linura-verify"
API = f"https://api.github.com/repos/{REPO}/actions"
MAX_BYTES = 2 << 20
MAX_RUNS = 100
ROLES = {"pull_request": ("head", "merge"), "push": ("revision",)}
CHECKOUT = "Run actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1"
STEPS = ("Set up job", CHECKOUT, "Check revision and provision the pinned compilers",
         "Run the full check without network access as the runner", "Post " + CHECKOUT, "Complete job")


def positive(value):
    return type(value) is int and 0 < value < 2**63


def matches(row, **expected):
    # JSON booleans and integers compare equal in Python.
    return type(row) is dict and all(k in row and type(row[k]) is type(v) and row[k] == v for k, v in expected.items())


def instant(value):
    require(type(value) is str and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", value),
            "expected whole UTC seconds")
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")


def seconds(start, end):
    return int((end - start).total_seconds())


def check_steps(steps, start, end, *, names=STEPS):
    require(type(steps) is list and len(names) <= len(steps) <= 32, "invalid CI step inventory")
    required = []
    number = 0
    previous = start
    for step in steps:
        require(matches(step, status="completed") and positive(step.get("number")) and number < step["number"]
                and type(step.get("name")) is str and step["name"], "invalid CI step")
        number = step["number"]
        if step["name"] in names:
            required.append(step["name"])
        elif step.get("conclusion") == "skipped":
            continue  # Conditional auxiliary steps are outside the measured gate.
        require(step.get("conclusion") == "success", "unsuccessful CI step")
        begin, finish = instant(step.get("started_at")), instant(step.get("completed_at"))
        require(previous <= begin <= finish <= end, "inconsistent CI step times")
        previous = finish
    require(tuple(required) == names, "missing or reordered CI steps")


def check_repository(run):
    for key in ("repository", "head_repository"):
        require(matches(run.get(key), id=1514908880, full_name=REPO, private=False), "wrong CI repository")


def check_runner(job, pin, branch, workflow):
    require(matches(job, run_id=pin["id"], run_attempt=pin["attempt"], run_url=f"{API}/runs/{pin['id']}",
                    workflow_name=workflow, head_sha=pin["sha"], head_branch=branch, labels=["ubuntu-24.04"],
                    runner_group_name="GitHub Actions", runner_group_id=0)
            and positive(job.get("id")) and positive(job.get("runner_id"))
            and job.get("url") == f"{API}/jobs/{job['id']}", "unexpected CI job")


def check_run(item):
    require(type(item) is dict and set(item) == {"expected", "run", "jobs"}, "invalid capture entry")
    pin, run, page = item["expected"], item["run"], item["jobs"]
    require(type(pin) is dict and set(pin) == {"id", "attempt", "event", "sha"}
            and positive(pin["id"]) and positive(pin["attempt"])
            and type(pin["event"]) is str and pin["event"] in ROLES
            and type(pin["sha"]) is str and re.fullmatch("[0-9a-f]{40}", pin["sha"])
            and pin["sha"] != "0"*40, "invalid expected run")
    url = f"{API}/runs/{pin['id']}"
    require(matches(run, id=pin["id"], run_attempt=pin["attempt"], event=pin["event"], head_sha=pin["sha"],
                    name="CI", workflow_id=471413012, path=".github/workflows/ci.yml", url=url,
                    status="completed", conclusion="success") and positive(run.get("run_number"))
            and matches(run.get("head_commit"), id=pin["sha"]), "unexpected CI run")
    check_repository(run)
    branch = run.get("head_branch")
    require(type(branch) is str and branch and (branch == "main") == (pin["event"] == "push"),
            "unexpected CI branch")
    created, launched, updated = (instant(run.get(k)) for k in ("created_at", "run_started_at", "updated_at"))
    require(created <= launched <= updated, "invalid run timestamps")
    # created_at belongs to the original run. Never charge earlier attempts to a rerun.
    origin = created if pin["attempt"] == 1 else launched
    roles = ROLES[pin["event"]]
    require(matches(page, total_count=len(roles)) and type(page.get("jobs")) is list
            and len(page["jobs"]) == len(roles), "incomplete CI job export")
    rows = []
    for job in page["jobs"]:
        check_runner(job, pin, branch, "CI")
        require(matches(job, status="completed", conclusion="success"), "unsuccessful CI job")
        role = next((role for role in roles if job.get("name") == f"Repository checks ({role})"), None)
        require(role and all(row["role"] != role for row in rows), "wrong or duplicate CI job")
        queued, start, end = (instant(job.get(k)) for k in ("created_at", "started_at", "completed_at"))
        require(launched <= queued <= start < end <= updated, "invalid job timestamps")
        check_steps(job.get("steps"), start, end)
        rows.append(dict(role=role, id=job["id"], runner_id=job["runner_id"],
                         created_at=job["created_at"], started_at=job["started_at"], completed_at=job["completed_at"],
                         dispatch_s=seconds(origin, queued), wait_s=seconds(queued, start), service_s=seconds(start, end)))
    return dict(**pin, number=run["run_number"], origin=run["created_at" if pin["attempt"] == 1 else "run_started_at"],
                first_creation_s=min(row["dispatch_s"] for row in rows),
                first_start_s=min(row["dispatch_s"] + row["wait_s"] for row in rows),
                completion_s=max(row["dispatch_s"] + row["wait_s"] + row["service_s"] for row in rows),
                jobs=sorted(rows, key=lambda row: row["role"]))


def occupancy(origin, jobs):
    # Equal endpoints release before acquisition. Count each positive-length span once.
    events = []
    for job in jobs:
        events.extend(((instant(job["started_at"]), 1, job["runner_id"]),
                       (instant(job["completed_at"]), -1, job["runner_id"])))
    active = set()
    histogram = Counter()
    previous = instant(origin)
    for when, change, runner in sorted(events):
        if when > previous:
            histogram[len(active)] += seconds(previous, when)
        if change == 1:
            require(runner not in active, "overlapping jobs on one runner")
            active.add(runner)
        else:
            active.remove(runner)
        previous = when
    busy = sum(duration for count, duration in histogram.items() if count)
    return dict(window_s=sum(histogram.values()), busy_s=busy, peak_jobs=max(histogram),
                seconds_by_active_jobs={str(k): histogram[k] for k in sorted(histogram)},
                service_job_s=sum(job["service_s"] for job in jobs), wait_job_s=sum(job["wait_s"] for job in jobs))


def summarize(capture):
    require(matches(capture, format=CAPTURE) and set(capture) == {"format", "runs"}
            and type(capture["runs"]) is list and 1 <= len(capture["runs"]) <= MAX_RUNS, "invalid CI capture")
    runs = sorted((check_run(item) for item in capture["runs"]), key=lambda row: (row["origin"], row["id"]))
    jobs = [job for run in runs for job in run["jobs"]]
    for rows, field in ((runs, "id"), (runs, "number"), (jobs, "id")):
        require(len({row[field] for row in rows}) == len(rows), "duplicate CI observation")
    by_role = {}
    for role in sorted({job["role"] for job in jobs}):
        rows = [job for job in jobs if job["role"] == role]
        by_role[role] = dict(count=len(rows), **{key: distribution([row[key] for row in rows])
                                                for key in ("dispatch_s", "wait_s", "service_s")})
    return dict(format=REPORT, diagnostic_only=True, repository=REPO, label="ubuntu-24.04",
                runs=runs, by_role=by_role, observed=occupancy(runs[0]["origin"], jobs))


def read_export(path):
    data = storage.read_regular(Path(path).absolute(), MAX_BYTES, "runner capture")
    require(len(data) <= MAX_BYTES, "oversized runner capture")
    repository.scan_json(data, max_depth=24, max_string=65536, ascii_only=False)
    return repository.parse_json(data.decode("utf-8"), "runner capture", integer_only=True)


def main(argv):
    if len(argv) != 1:
        print("usage: runner_capacity.py EXPORT.json", file=sys.stderr)
        return 2
    try:
        result = summarize(read_export(argv[0]))
    except (ValueError, OSError, RuntimeError):
        # Paths, keys and REST metadata can contain private or untrusted strings.
        print("Invalid or incomplete CI runner capture", file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True, allow_nan=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
