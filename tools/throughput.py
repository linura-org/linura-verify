"""Descriptive throughput of complete UTC windows. No job, review or merge authority."""

from collections import Counter, defaultdict
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools import benchmark, native, repository, storage  # noqa: E402
from tools.repository import ROOT, require  # noqa: E402

DAY = 86400
MAX_DAYS = 7
MAX_ROWS = 8192
CONCLUSIONS = ("success", "failure", "cancelled", "neutral", "skipped", "timed_out",
               "action_required", "startup_failure", "stale")
LIMIT = 8 << 20
REPO = "linura-org/linura-verify"
WORKFLOW = 471413012
TARGETS = (100, 150, 200)


def stamp(text):
    require(type(text) is str and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", text),
            "expected whole UTC seconds")
    return int(datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp())


def utc(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat().replace("+00:00", "Z")


def oid(value):
    return type(value) is str and re.fullmatch("[0-9a-f]{40}", value) and value != "0"*40


def positive(value):
    return type(value) is int and 0 < value < 2**63


def git_env():
    return dict(PATH=os.defpath, LC_ALL="C", GIT_NO_REPLACE_OBJECTS="1", GIT_NO_LAZY_FETCH="1",
                GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="",
                GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0")


def history(tip):
    require(oid(tip), "expected pinned main SHA")
    env = git_env()
    data = native.run_tool(["git", "rev-list", "--first-parent", "--parents", "--timestamp",
                            "--max-count=2049", tip], cwd=ROOT, env=env, limit=1 << 20, timeout=15, capture_errors=True)
    return [line.split() for line in data.decode("ascii").splitlines()]


def chain(pulls, commits, tip, start, end):
    """Match every first-parent commit through the predecessor of the oldest window."""
    by_sha = {}
    seen = set()
    for pull in pulls:
        require(positive(pull.get("number")) and pull["number"] not in seen and "merged_at" in pull,
                "missing or duplicate pull")
        seen.add(pull["number"])
        if pull["merged_at"] is None:
            continue
        sha = pull.get("merge_commit_sha")
        require(oid(sha) and sha not in by_sha and oid(pull.get("head")) and oid(pull.get("base"))
                and type(pull.get("branch")) is str and pull["branch"] and pull.get("state") == "closed"
                and pull.get("draft") is False, "invalid landing")
        merged = stamp(pull["merged_at"])
        opened = stamp(pull.get("created_at"))
        require(opened <= merged <= end, "inconsistent landing times")
        by_sha[sha] = dict(pr=pull["number"], sha=sha, head=pull["head"], branch=pull["branch"],
                           base=pull["base"], opened=opened, merged=merged)
    expected, later = tip, end
    rows = []
    for line in commits:
        require(len(line) == 3 and line[1] == expected and oid(line[2]) and expected in by_sha,
                "unmapped or non-squash main commit")
        row = by_sha[expected]
        # The public merge event can follow commit creation by one second.
        require(row["merged"] <= later and row["merged"] - int(line[0]) in (0, 1),
                "landing disagrees with main history")
        rows.append(dict(row, parent=line[2]))
        if row["merged"] <= start:
            break
        expected, later = line[2], row["merged"]
    require(rows and rows[-1]["merged"] <= start, "missing preceding main")
    require({k for k, row in by_sha.items() if row["merged"] > start} == {row["sha"] for row in rows[:-1]},
            "off-chain landing")
    require(len({(row["branch"], row["head"]) for row in rows}) == len(rows), "ambiguous pull revision")
    return list(reversed(rows))


def index_runs(runs, landings, start, end):
    pushes, by_ref = defaultdict(list), defaultdict(list)
    ids = set()
    latest = 0
    known = {row["sha"] for row in landings}
    for run in runs:
        event, branch, revision = run.get("event"), run.get("head_branch"), run.get("head_sha")
        require(positive(run.get("id")) and run["id"] not in ids and positive(run.get("run_attempt"))
                and type(branch) is str and branch and oid(revision)
                and event in ("push", "pull_request") and run.get("workflow_id", WORKFLOW) == WORKFLOW,
                "ambiguous CI identity")
        ids.add(run["id"])
        created, updated = stamp(run.get("created_at")), stamp(run.get("updated_at"))
        started = run.get("run_started_at")
        require(created <= updated and (started is None or created <= stamp(started) <= updated),
                "invalid run times")
        latest = max(latest, updated)
        status, outcome = run.get("status"), run.get("conclusion")
        if status == "completed":
            require(outcome in CONCLUSIONS and (outcome != "success" or started is not None),
                    "missing run conclusion or start")
        else:
            require(status in ("queued", "in_progress", "waiting", "pending", "requested")
                    and outcome is None, "invalid pending run")
        links = run.get("pull_requests")
        require(type(links) is list and len(links) <= 1 and all(
            type(link) is dict and positive(link.get("number")) and oid(link.get("head")) and oid(link.get("base"))
            for link in links), "invalid pull linkage")
        item = dict(id=run["id"], branch=branch, revision=revision, attempt=run["run_attempt"], created=created,
                    updated=updated, outcome=outcome, pulls=links)
        if event == "push":
            require(branch == "main" and (not start < created <= end or revision in known), "unexpected main push")
            pushes[revision].append(item)
        else:
            by_ref["branch", branch].append(item)
            if links:
                by_ref["number", links[0]["number"]].append(item)
    require(latest >= end, "run capture ends before the window")
    return pushes, by_ref


def status(candidates, earliest, cutoff, *, strictly_before=False):
    if not candidates:
        return "missing", None
    if len(candidates) != 1:
        return "ambiguous", None
    run, = candidates
    if run["created"] < earliest:
        return "stale", run
    if run["created"] > cutoff:
        return "after_cutoff", run
    if run["attempt"] != 1:
        return "retry", run
    if run["updated"] > cutoff or not run["outcome"]:
        return "unfinished", run
    if strictly_before and run["updated"] == cutoff:
        return "same_second", run
    return run["outcome"], run


def pull_status(row, by_ref):
    # A linked run can contradict the branch lookup. Count a run matching both only once.
    refs = (("branch", row["branch"]), ("number", row["pr"]))
    possible = {run["id"]: run for ref in refs for run in by_ref[ref]
                if row["opened"] <= run["created"] <= row["merged"]}.values()
    if not possible:
        return "missing", None
    latest = max(run["created"] for run in possible)
    outcome, run = status([r for r in possible if r["created"] == latest], row["opened"], row["merged"],
                          strictly_before=True)
    if run:
        if run["revision"] != row["head"]:
            return "stale", run
        links = run["pulls"]
        if run["branch"] != row["branch"] or (links and (
                links[0]["number"] != row["pr"] or links[0]["head"] != row["head"])):
            return "unlinked", run
        # A retry keeps the original creation time. Its earlier attempts are unavailable.
        if outcome == "success" and any(r["attempt"] > 1 and r["revision"] == row["head"]
                                        and r["updated"] >= latest for r in possible):
            return "retry", None
    return outcome, run


def distribution(values):
    return dict(count=len(values), **benchmark.distribution(values)) if values else dict(count=0, median=None, p95=None)


def window(end, landings, pushes, by_ref, *, span=DAY):
    start = end - span
    rows, elapsed = [], defaultdict(list)
    for i, row in enumerate(landings):
        merged, sha = row["merged"], row["sha"]
        if not start < merged <= end:
            continue
        previous = landings[i-1]
        following = landings[i+1]["merged"] if i+1 < len(landings) else None
        before, prior = status(pushes[previous["sha"]], previous["merged"], merged, strictly_before=True)
        head, pr_run = pull_status(row, by_ref)
        main, push = status(pushes[sha], merged, end)
        comparable = (following is not None and following <= end and push is not None
                      and push["created"] >= merged and push["attempt"] == 1)
        overtaken = comparable and (not push["outcome"] or push["updated"] > following)
        tied = comparable and push["outcome"] is not None and push["updated"] == following
        linked_base = pr_run["pulls"][0]["base"] if pr_run and pr_run["pulls"] else None
        base_matches = row["base"] == row["parent"] and linked_base in (None, row["parent"])
        after_parent = pr_run is not None and pr_run["created"] > previous["merged"]
        confirmed = head == main == "success"
        guarded = confirmed and after_parent and base_matches and before == "success" and not overtaken and not tied
        elapsed["open_to_merge"].append(merged - row["opened"])
        if previous["merged"] > start:
            elapsed["merge_interval"].append(merged - previous["merged"])
        if head == "success":
            elapsed["pr_ci"].append(pr_run["updated"] - pr_run["created"])
        if main == "success":
            elapsed["merge_to_main"].append(push["updated"] - merged)
        if confirmed:
            elapsed["open_to_main"].append(push["updated"] - row["opened"])
        rows.append(dict(number=row["pr"], opened_at=utc(row["opened"]), merged_at=utc(merged),
                         head=row["head"], landed=sha, preceding_run=prior and prior["id"],
                         parent=row["parent"], reported_base=row["base"], run_base=linked_base, base_matches=base_matches,
                         pr_run=pr_run and pr_run["id"], push_run=push and push["id"], pr=head, main=main,
                         pr_created_at=pr_run and utc(pr_run["created"]), after_parent=after_parent,
                         pr_updated_at=pr_run and utc(pr_run["updated"]), main_updated_at=push and utc(push["updated"]),
                         preceding_main=before, overtaken=overtaken, tied=tied, run_confirmed=confirmed, guarded=guarded))
    return dict(start_exclusive=utc(start), end_inclusive=utc(end), landings=len(rows),
                run_confirmed=sum(r["run_confirmed"] for r in rows), guarded=sum(r["guarded"] for r in rows),
                reported_base_mismatches=sum(not r["base_matches"] for r in rows),
                overtaken_pushes=sum(r["overtaken"] for r in rows),
                overtaken_successes=sum(r["overtaken"] and r["main"] == "success" for r in rows),
                outcomes={key: dict(Counter(r[key] for r in rows)) for key in ("pr", "main", "preceding_main")},
                seconds={key: distribution(elapsed[key]) for key in
                         ("open_to_merge", "merge_interval", "pr_ci", "merge_to_main", "open_to_main")}, rows=rows)


def summarize(data, tip, end, days, commits):
    require(oid(tip) and type(days) is int and 1 <= days <= MAX_DAYS, "invalid window request")
    end = stamp(end)
    start = end - days * DAY
    repo = data.get("repo")
    require(type(repo) is dict and repo.get("full_name") == REPO and repo.get("id") == 1514908880
            and repo.get("private") is False and repo.get("default_branch") == "main", "wrong repository")
    for key in ("pulls", "runs", "branches", "workflows"):
        require(type(data.get(key)) is list and 0 < len(data[key]) <= MAX_ROWS
                and all(type(item) is dict for item in data[key]), "invalid export inventory")
    require([b.get("sha") for b in data["branches"] if b.get("name") == "main"] == [tip], "main changed")
    workflows = [(w.get("id"), w.get("path"), w.get("state")) for w in data["workflows"]
                 if w.get("path") == ".github/workflows/ci.yml" or w.get("id") == WORKFLOW]
    require(workflows == [(WORKFLOW, ".github/workflows/ci.yml", "active")], "unknown CI workflow")
    landings = chain(data["pulls"], commits, tip, start, end)
    pushes, by_ref = index_runs(data["runs"], landings, start, end)
    windows = [window(start + i * DAY, landings, pushes, by_ref) for i in range(1, days + 1)]
    if "pipeline" in data:
        from tools import pipeline

        return pipeline.summarize(data, tip, start, end, landings, pushes, by_ref, windows)
    return dict(format="linura-verify.throughput/v1", diagnostic_only=True, repository=REPO, main=tip,
                windows=windows, targets=[dict(per_day=goal, required_mean_interval_s=DAY//goal,
                                              windows_reaching_guarded_count=sum(w["guarded"] >= goal for w in windows))
                                          for goal in TARGETS])


def load(directory, *, detailed=False):
    def read(name):
        data = storage.read_regular(directory / (name + ".json"), LIMIT, "throughput input")
        require(len(data) <= LIMIT, "oversized throughput input")
        repository.scan_json(data, max_depth=16, max_string=65536, ascii_only=False)
        return repository.parse_json(data.decode("utf-8"), name, integer_only=True)
    names = ("repo", "branches", "workflows", "pulls", "runs")
    return {name: read(name) for name in (names + ("pipeline",) if detailed else names)}


def main(argv):
    if argv == ["--help"]:
        print("usage: throughput.py [--pipeline] MAIN_SHA END_UTC DAYS DIRECTORY")
        print("I15 diagnostic. Pipeline v1 retains historical effort letters. "
              "Use pipeline-capture/v2 to report W1–W7, including legacy rows. "
              "Use v3 to join optional engineering observations to the same pinned history.")
        print("       throughput.py --efficiency BENCHMARK_JSON")
        return 0
    if len(argv) == 2 and argv[0] == "--efficiency":
        from tools import engineering, real_workload

        try:
            record = real_workload.read_sample(argv[1])
            result = engineering.efficiency(record)
            require(benchmark.comparable(real_workload.read_sample(argv[1])) == benchmark.comparable(record),
                    "benchmark changed while reading")
        except (ValueError, KeyError, TypeError, OSError, RuntimeError, OverflowError):
            print("Incomplete, ambiguous or inconsistent benchmark", file=sys.stderr)
            return 2
        print(json.dumps(result, sort_keys=True))
        return 0
    detailed = argv[:1] == ["--pipeline"]
    if detailed:
        argv = argv[1:]
    if len(argv) != 4:
        print("usage: throughput.py [--pipeline] MAIN_SHA END_UTC DAYS DIRECTORY", file=sys.stderr)
        return 2
    try:
        tip, end, days, folder = argv
        require(re.fullmatch("[1-7]", days), "invalid day count")
        directory = Path(folder).absolute()
        data = load(directory, detailed=detailed)
        result = summarize(data, tip, end, int(days), history(tip))
        again = load(directory, detailed=detailed)
        require(benchmark.comparable(again) == benchmark.comparable(data), "exports changed while reading")
    except (ValueError, OSError, RuntimeError, OverflowError, subprocess.SubprocessError):
        print("Incomplete, ambiguous or inconsistent throughput inputs", file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
