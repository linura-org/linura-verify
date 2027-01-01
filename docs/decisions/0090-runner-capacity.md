# 0090 · Measure observed CI concurrency and time in service

> **Current cross-reference.** I10 measures runner occupancy and scheduling. [I15](0093-throughput-windows.md) separately measures how often changes land and pass verification.

Track I needs to distinguish slow checks from delays before checks start. The [offline reader](../../tools/runner_capacity.py) describes selected successful jobs in this repository's [CI workflow](../../.github/workflows/ci.yml). It changes no workflow, scheduling, account plan or verification gate.

## Reproduce the observation

The following selection includes two pushes to main and three pull requests with overlapping checks. The pins are historical. The two jobs for a pull request both report the run's head SHA. Their names distinguish the head and merge roles. These records alone cannot identify the tested merge commit or prove the checkout, isolation or checks actually ran.

Optional online collection uses a trusted GitHub CLI with read access to public Actions metadata. Run from a reviewed checkout. Only the fixed IDs below select requests. Fetch the attempt's jobs before checking the latest run. A later rerun or missing export invalidates this reproduction. Keep the raw file private outside the checkout because REST objects can include personal metadata. Do not commit the exports.

```sh
umask 077
capture_dir=$(mktemp -d) || exit 1
python3 -I -B - "$capture_dir/export.json" <<'PY'
import json
from pathlib import Path
import subprocess
import sys

selection = [
    (52895909215, "push", "f6f3ec517ea4dd44ac903eaee9d990096aaa64de"),
    (52896076144, "pull_request", "519eafcd7bc70e471e9434b93300c4b6d27e6076"),
    (52897050923, "pull_request", "b447d5e946490f43cf024b1eaab59bf37d2173e4"),
    (52897596650, "push", "c475bf03e83d105bf888c67b4febb13dc5162b6e"),
    (52897749778, "pull_request", "5e09c832d30e1b5ede46f1b41797389d1cfd412f"),
]

def get(path):
    endpoint = "repos/linura-org/linura-verify/actions/runs/" + path
    return json.loads(subprocess.check_output(
        ["gh", "api", "--hostname", "github.com", "--method", "GET", endpoint], timeout=30))

runs = []
for number, event, sha in selection:
    expected = dict(id=number, attempt=1, event=event, sha=sha)
    jobs = get(f"{number}/attempts/1/jobs?per_page=100")
    runs.append(dict(expected=expected, run=get(str(number)), jobs=jobs))
with Path(sys.argv[1]).open("x", encoding="utf-8") as out:
    json.dump(dict(format="linura-verify.runner-capture/v1", runs=runs), out, ensure_ascii=False)
PY
```

The analysis itself needs only Python and a saved file.

```sh
python3 -I -B tools/runner_capacity.py "$capture_dir/export.json"
```

For another selection, pin the expected run ID, attempt, event and full SHA independently before collecting. Use the same attempt in the jobs URL. Preserve both REST objects including the job page's total count and ordered steps. The reader accepts a regular file up to 2 MiB with 1–100 runs, integer JSON numbers, unique keys, at most 24 nesting levels and 65,536 bytes per string. It emits one deterministic JSON report or exits 2 without a report on invalid input. The output excludes branch names, runner names, actors, commit text and paths.

## What counts

Require the public repository and workflow IDs, same-repository head, exact run and job links, matching attempt, event, SHA and branch, completed success and the full matrix. A pull request requires one head and one merge job. A push to main requires one revision job. Expect the GitHub Actions runner group and only the `ubuntu-24.04` label. Check the ordered setup, pinned checkout, compiler provisioning, full check, cleanup and completion steps. Conditional auxiliary steps can be skipped. Reject duplicate run IDs, run numbers or job IDs, overlapping service on one runner, inconsistent timestamps and incomplete reruns. Ignore unrelated REST metadata. [Tests](../../tests/test_runner_capacity.py) include a missed gate, a stale attempt and simultaneous release and reuse.

Use whole UTC seconds. For attempt one the origin is workflow creation. For a full rerun use `run_started_at` because `created_at` still describes the original run. Each job contributes three separate intervals.

| Field | Interval |
| --- | --- |
| `dispatch_s` | Origin to job creation |
| `wait_s` | Job creation to job start |
| `service_s` | Start to completion, including setup and cleanup |

The first two intervals can include scheduling, workflow concurrency policy, provisioning and reporting delay. Neither isolates runner scarcity. Report time to the first job creation, first start and last job completion from the origin. Do not use the mutable workflow update timestamp for completion. At equal timestamps, release jobs before counting starts. The histogram covers the earliest selected origin through the last job completion, including idle gaps. Busy seconds count time with any selected job running. Job-seconds sum each job independently. Report per-role medians and leave p95 empty below 20 observations.

## Observed sample

| CI run number | First creation (s) | First start (s) | Last completion (s) | Service by role (s) |
| --- | ---: | ---: | ---: | --- |
| 364 | 0 | 3 | 582 | revision 579 |
| 365 | 1 | 3 | 627 | head 624, merge 561 |
| 367 | 16 | 17 | 785 | head 767, merge 703 |
| 368 | 0 | 2 | 718 | revision 716 |
| 369 | 1 | 3 | 767 | head 764, merge 580 |

The eight jobs spent 16 job-seconds between creation and start, with individual waits of 1–3 seconds. Run 367 spent another 16 seconds before either job existed. Together the jobs occupied 5,294 job-seconds over a 1,692-second window, with 1,689 busy seconds. Five jobs were active together for 359 seconds. Concurrent jobs occupy slots that other work might need. This sample cannot show whether another job was delayed or how much time a different schedule would save.

This is a selected successful sample across different revisions. Omitted runs, failures, cancellations and other repositories could consume capacity too. The data cannot establish a quota, billing, spare capacity, general latency distribution or a speedup. Trust the collector for selection, freshness and accurate timestamps. Consistency checks cannot detect a jointly fabricated export or a newer head after collection. These diagnostics cannot substitute for fresh checks on the exact revision, offline replay measurements or qualification.

## Opt-in scheduling comparison

Use the [standard runner trial](../../.github/workflows/runner-trial.yml) to ask a narrower question. Does allowing a second standard job finish the same two independent groups of tests sooner on one main revision? It never runs on pull requests, pushes or a schedule. It does not change the required CI matrix or use larger runners.

After the workflow lands, an authorized maintainer can select **Standard runner trial** in Actions, choose `main`, supply its independently checked full current commit SHA as `revision` and enable `confirm`. Leave confirmation off to schedule no work. Use a fresh dispatch for another observation. Only attempt one is eligible. A dispatch can use four work jobs and one reporting job, each capped at five minutes. Separate dispatches share one concurrency group. Coordinate with maintainers to avoid competing with required CI.

The workflow accepts the public upstream repository on main. Before checkout each job compares the requested SHA, workflow SHA, event SHA and current main tip. Checkout pins both the action and the revision, discards credentials and checks the actual checkout. The report checks main again immediately before printing. These are point-in-time checks. A later push makes the observation historical. No run output grants merge or qualification authority.

Each round runs the same [fixed Python test groups](../../tools/runner_trial.py) on fresh `ubuntu-24.04` runners. The first round caps concurrency at one and the second at two. Each test process has a two-minute limit and an empty starting environment with only a temporary home and fixed search path. It receives no token, submitted code, user-selected test path or external artifact.

| Group | Included modules | Tests per pass |
| --- | --- | ---: |
| models | Interface, dependency scaling, workgroup | 41 |
| policy | Storage, trust, trust paths | 45 |

Each group runs twice in its job to reduce the effect of one-second timestamp resolution. Each round therefore requires 172 test executions. Reject a zero-length test interval. Review count changes together with the selected tests before updating this inventory. A missing, skipped or failed test invalidates the run. The trial does not bootstrap compilers or repeat native verification.

Use the final `linura-verify.runner-trial/v1` log line only if the workflow finished successfully. The reporting job reads the current run and its attempt-specific job list directly from Actions. Expect exactly the four successful jobs with their ordered steps, plus the active reporter. Fail on missing or contradictory data, including job overlap in the serial round or starting a parallel job before the serial jobs finish. The reporter consumes no output produced by the work jobs.

Compare `window_s` from workflow start through the last serial completion against the interval from that boundary through the last parallel completion. Each window includes dispatch delays. `wait_job_s` sums creation-to-start intervals. `eligible_wait_job_s` starts each wait at the later of job creation and round eligibility, so an early job record cannot charge a previous round to the next round's eligible wait. Both can include the workflow's own concurrency restrictions. `service_job_s` includes runner setup and cleanup. `test_overlap_s` counts only simultaneous test-step seconds, including their checkout checks. A second runner may overlap only during setup or never become available.

A negative `parallel_minus_serial_s` means the second round finished in less elapsed time. Inspect `parallel_minus_serial_job_s` alongside it to see the service cost. Report both outcomes even if the second round was slower. Sequential order, resource contention, host variation and timing resolution can affect the difference. Compare repeated complete observations on one revision before making a scheduling decision. [Local controls](../../tests/test_runner_trial.py) exercise the arithmetic and rejection paths. A dispatch is required for a hosted result. This comparison cannot predict full verification throughput, prove a speedup or identify the account limit.
