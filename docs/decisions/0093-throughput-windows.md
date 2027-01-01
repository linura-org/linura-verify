# 0093 · Count observed throughput in complete UTC windows

> **Current cross-reference.** The [I15 pipeline report](0103-pipeline-latency.md) uses these same complete windows when separating queue delays from service times.

Use [the offline counter](../../tools/throughput.py) to measure landing frequency and the delay between opening a pull request, landing it and recording a successful main run. Separate all landings from those with matching CI runs and those with evidence of orderly integration. These measurements do not check job contents, merge trees, review provenance or reviewer independence. They cannot authorize a merge, certify a gate or change the FIFO policy.

## Freeze the inputs

From a trusted, complete local repository, pin the main commit at the end of the observation. Supply its full lowercase SHA, the end time in whole UTC seconds, one through seven consecutive days and a directory of saved JSON exports. For example, the following observation ends at the landing of PR 93.

```sh
python3 -I -B tools/throughput.py eb9046cf95c533050a38d96e01bcf4d49832ceac \
  2026-12-31T05:10:26Z 2 "$snapshot"
```

The snapshot comes from a separate trusted collector. Preserve all pages of the public upstream repository's REST responses for the interval plus its preceding main landing, earlier PR runs and later updates needed to cover the end time. Include successful, unsuccessful and unfinished attempts. Keep the export directory private outside the checkout. The command performs no network requests and emits no PR titles or actor names.

| File | Required projection |
| --- | --- |
| `repo.json` | Repository object with `id`, `full_name`, `private` and `default_branch` |
| `branches.json` | Branch array with one `main` entry using `name` and `sha` from its commit |
| `workflows.json` | Workflow array with `id`, `path` and `state` including active CI workflow 471413012 |
| `pulls.json` | All main-target PRs in scope with `number` and explicit `merged_at`. For merged PRs retain `created_at`, `state`, `draft`, `merge_commit_sha`, `head` from head SHA, `branch` from head ref and `base` from base SHA. |
| `runs.json` | Runs from that CI workflow only, filtered to pull requests and pushes to main. Retain `id`, `event`, `run_attempt`, `status`, `conclusion`, `created_at`, `run_started_at`, `updated_at`, `head_sha`, `head_branch` and `pull_requests`. Project each linked PR to `number`, `head` and `base` SHAs. Retain `workflow_id` where available. |

The reader bounds each regular file to 8 MiB and each array to 8,192 records. It rejects duplicate keys, non-integer JSON numbers, inconsistent identities and exports that change during analysis. A run update at or beyond the endpoint is necessary to show the capture reached the cutoff. This cannot prove completeness, authenticate the collector or detect a missing newer attempt. Reduced run projections without workflow IDs rely on the collector's filter. A snapshot of current main cannot replace a historical snapshot. Missing, shallow or inconsistent landing history stops the analysis with exit 2 and no report.

## Count the denominator first

Use adjacent windows of 86,400 seconds, excluding the start and including the end. Walk main's first parents from the pinned tip through one predecessor before or at the oldest start. Require one merged PR per commit and one parent per landing. Allow up to 2,048 landings. Require the GitHub merge timestamp to match the commit time or follow it by one second, as seen in the captured squash history. Reject unrelated direct pushes, a missing intermediate commit or a merged PR outside that chain. Follow history order even when PR numbers are out of sequence. This reconstructs the observed landings without assuming FIFO compliance.

* **Landings** include every PR in the window, even if its tests failed or the corresponding push was cancelled.
* **Run-confirmed** requires a successful CI run for the final PR head and branch, completed strictly before landing, and a successful main push run on the landed SHA by the cutoff. Use the latest run created during that PR's lifetime matching its branch or explicitly linked to its number. Count a run matching both once. A contradictory branch withholds confirmation. An older success cannot replace a newer stale or failed run. Empty PR links require matching by head and branch. Conflicting links, ambiguous timestamps, retries and duplicate push runs cannot supply confirmation. A retry keeps its original creation time. If an older run on the final head has a retry updated at or after the selected run's creation, withhold confirmation because earlier attempt details are unavailable. A success after the cutoff gives no credit.
* **Guarded** additionally requires a successful run on the immediate predecessor before this landing, including the first landing's predecessor outside the window. The PR run must have been created strictly after that predecessor landed. The current push must finish before the next in-window landing. Equal-second updates cannot establish strict ordering. Check the reported PR base and any linked run base against the actual parent. An older recorded base withholds this stronger count. It cannot prove the wrong checkout ran.
* **Overtaken** means the next main landing occurred while the earlier push still lacked a recorded conclusion. Compare only a unique first-attempt push created at or after its landing. A pending update in the same second as the next landing still lacks a conclusion. Only a completed run can tie. The report counts overtaken successes separately.

Use the run's update time as an observable proxy for completion. Metadata updates can occur after execution. These timestamps cannot establish the exact completion time of an individual job. Durations use seconds. PR CI latency runs from the selected run's creation to its update. Open-to-main includes review and queue time. Merge intervals require two consecutive landings in the same window. Use the [existing measurement rule](../../tools/benchmark.py) for medians and nearest-rank p95, withholding p95 below twenty observations.

## Optional pipeline observation

Use the [pipeline extension](0103-pipeline-latency.md) on the same exports
to measure stage timing, actual runner overlap, queue availability,
speculation and rolling guarded throughput. The default report is unchanged.

## Historical observation

The two windows end at 05:10:26 UTC on the dates below. The [tests](../../tests/test_throughput.py) use synthetic histories, independently of this observation.

| End | Landed | Run-confirmed | Guarded | Cancelled pushes | Overtaken successes | Reported base mismatches |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 2026-12-30 | 19 | 19 | 17 | 0 | 1 | 1 |
| 2026-12-31 | 56 | 41 | 31 | 14 | 7 | 20 |

The second day had 35 successful predecessor checks before the next landing and 21 still unfinished. PR 93's main run started after the window ended. Its later success is excluded. The 55 merge intervals had a median of 950 seconds and p95 of 1,788 seconds. For the 41 successful main runs recorded in time, median merge-to-update latency was 667 seconds and p95 was 1,003 seconds.

Sustaining 100, 150 or 200 landings per day requires a mean interval of at most 864, 576 or 432 seconds respectively. The report counts full windows reaching each guarded threshold. Neither observed day reached one. These are arithmetic objectives, with no extrapolation from a busy stretch or assumption that different revisions have comparable workloads. More windows and independent CI and review evidence are needed to claim sustained qualified performance.
