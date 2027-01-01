# 0103 · Measure integration from implementation through post-merge CI

> **Current cross-reference.** I15 extends the [complete-window counter](0093-throughput-windows.md). Keep stage durations separate from [W1–W7 engineering effort](../../ROADMAP.md#delivery-order).

## Reproduce an observation

Use the [complete-window inventory](0093-throughput-windows.md) from
the same pinned first-parent checkout. Add one bounded file
`pipeline.json` in the private export directory and select the optional
analysis. Both commands keep their inputs offline.

```sh
python3 -I -B tools/throughput.py --pipeline "$main" "$end" "$days" "$directory"
python3 -I -B -m unittest discover -s tests -p test_pipeline.py
```

[The reader](../../tools/throughput.py) checks the required five files,
first-parent history, pins, cutoff and attempt ordering as before. The
optional [pipeline analysis](../../tools/pipeline.py) joins additional
observations to that population. The input digest covers the parsed
exports, including the order of every array. Preserve them unchanged for
reproduction. Invalid, stale or contradictory inputs stop the report.
Only a complete day can contribute a throughput observation.

The three operational roles still coordinate exclusively through the
existing queue contract. A timestamp, job interval or prediction cannot
grant authority, authenticate a review, repair missing evidence, alter
a marker or qualify a build. Continue strict FIFO integration, fresh
independent review, mandatory checks and serialized main verification.

## Save a private projection

Use the same trusted collector and page boundaries as ADR 0093. For
**all** main-target pulls retain `created_at`, `state`, `head` and `base`.
For a closed unmerged pull retain `closed_at`. Each field ending in
`_at` is an absolute UTC time to whole seconds. Preserve open rows,
including drafts. Freeze the same observation end across exports. Never
copy raw comments, credentials, titles or log text into fixtures.

The additional file is an object containing exactly `format` equal to
`linura-verify.pipeline-capture/v1`, `main` and `end` matching the command,
and four arrays. Use an empty array for an unobserved source. Do not
substitute zeros. As for the other projections, each file is limited to
8 MiB and each top-level array to 8,192 records. Select and disclose job
or forecast samples explicitly when a full export would exceed that limit.

| Array | Projection |
| --- | --- |
| `timings` | One object per observed pull with integer `number` and `events`, the ordered list of literal timing bullets from its body. |
| `runners` | Selected entries of `runs` from the [standard runner capture](0090-runner-capacity.md). Include every required job and step for each selected successful run. Match the attempt, revision, branch, status and clocks to `runs.json`. |
| `profiles` | One object per instrumented job with numeric `job` ID, `objects`, `fallback`, `comparison`, `cold_ms`, `integration_ms` and `pressure_waits`. Use null for individual unknowns. |
| `forecasts` | One object per selected FIFO workflow run with `id`, `attempt`, `base` from head SHA, `started_at` from run start, `updated_at`, `conclusion`, `result` and `pair`. Include only completed in-window runs against observed main commits. |

The tests include [working joined samples](../../tests/test_pipeline.py)
and exercise the same CLI on a disposable projection. Keep event order.
Inputs never restore a previous report or enable a merge.

### Ownership and timestamps

Under the existing PR body heading `## Pipeline timing`, append one
bullet for each observed transition. Keep earlier lines verbatim.

    - YYYY-MM-DDTHH:MM:SSZ EVENT HEAD_SHA BASE_SHA

Both pins use full lowercase commit IDs. Record the implementation start
against the first submitted head and its pinned parent. Implementation
may finish on a different head. The reviewer owns its changes and any
subsequent substantive repair. Record the actual target base on reservation.
Keep that base fixed across synchronization, repair, review and merge.
The landed base must match the pinned first-parent history. Preserve
the final pair through review and merge.
An open draft's GitHub base field can advance before integration.

| Owner | Event sequence |
| --- | --- |
| Author | `implementation_start`, `author_handoff` |
| Internal reviewer | `review_start`, `review_handoff` |
| Merger | `fifo_reserved`, optional `sync_start` and `sync_complete`, `final_review_start`, `final_review_complete`, `merge_start` |
| Returned work | Merger records `repair_requested`. Reviewer records `repair_start`, optional `conflict_start` and `conflict_resolved`, then `repair_handoff`. Merger resumes at the same position, records any sync and obtains fresh final review. |

[Timing replay](../../tools/pipeline_timing.py) accepts an observed prefix
on an open pull, up to 256 lines. A new measured repair invalidates the
earlier review completion. Re-reading a prefix is idempotent. Duplicate
ownership rows, impossible transitions, missing pins and truncated landed
histories are rejected. A legacy record can explicitly include
`left_truncated` set to true if the first observed event was
`review_start`, `review_handoff` or `fifo_reserved`. These rows
supply only observed spans and prevent any claim of complete depth
coverage. If a sequence has a gap, omit the entire timing row and
retain the pull. Never
backfill from an automation's recollection. Observed durations include
waiting inside that stage. Time spent implementing before draft creation
is also included in total implementation time.

For historical bodies with multiple timing headings, replace `events`
with `sections`, one array of literal bullets per section in body order.
The same 256-line total limit applies. Require ordered, unique lines
within each section. Count repeated identical bullets across sections
once and report the duplicate count. Interleave sections by timestamp
with stable ties. Reject inconsistent order, conflicting events and
stale final pins. A legacy replacement `sync_complete` on a changed
head during or after a review supersedes that review. Keep completed
work in the service distribution. Infer neither a missing synchronization
start nor a new reservation. Only the replacement review can contribute
to the final gate. Supersession prevents a complete coverage claim.

When a merger actually paused for an advisory forecast, an observed
`forecast_wait_start` and `forecast_wait_end` pair can follow
`fifo_reserved` before synchronization. This measures a distinct
avoidable delay. Absence of the pair leaves that delay unknown.
Concurrent forecast execution alone never implies waiting and should
never delay integration.

### Counters from CI

Inspect only the full-check step **after group 1 design completes**.
The design suite itself exercises positive and negative paths and emits
similar messages. Join by GitHub job ID. Use these projections.

- Read diagnostic preparation mode `compiled` or `restored` from the
  actual build, or the corresponding staging and verified restore lines.
  A cache transport hit alone cannot establish verified reuse.
- Set `fallback` to true for an observed cache attempt that required
  compilation, false for verified reuse. Leave it null when lookup
  evidence is unavailable. Use `comparison` value `fresh` after a
  successful compiled-versus-restored comparison, `warm` after the
  pinned warm inventory check or `unreviewed` when the cache profile
  was unavailable and the full compilation path ran. An integrity or
  comparison failure always fails the job.
- Convert group 8 `cold` and `integration` completion seconds to integer
  milliseconds. Use the outer phase only. Read `pressure_waits` from
  the diagnostic schedule. These are pressure observations, not a
  duration or a count of lost runner slots.
  When available, project the cold schedule as a separate optional
  `cold_schedule` object with exactly its `pressure_waits`, `io_backoffs`
  and `overlap_ns` counters. I/O backoffs are a subset of pressure waits.
  Actual worker overlap cannot exceed the outer cold duration, allowing
  one millisecond for rounding. Older jobs supply no schedule samples.
- For successful advisory workflows classify the actual observation as
  `published`, `discarded`, `blocked`, `no_pair` or `unknown`.
  Only a published pair has a non-null `pair`. Retain its `prediction`
  digest and `heads`, the two ordered arrays of PR number and commit
  ID from the build result. For any unsuccessful conclusion both fields
  are null. A timely exact match to both subsequent landing heads is a
  proxy for potential usefulness. It cannot prove the result was used
  or that either tree was verified. Distinguish an explicit discard
  from failure, a late prediction, a changed pair or an unresolved tail.

## Interpret the report

- Each latency includes sample count and median. Nearest-rank p90 and
  p95 require at least ten and twenty observations respectively. Missing
  samples stay visible. Service spans cover the selected jobs. The
  runner histogram measures their actual overlap and occupancy. It
  cannot establish plan-wide utilization or justify a runner upgrade.
- `run_overlap` includes dispatch, queue and update latency from GitHub.
  `job_overlap` intersects actual preceding main service with the union
  of next head and proposed-merge service, counting simultaneous work
  once. Exclude stale heads, earlier bases and unsuccessful prerequisites.
  `concurrent_service` counts positive overlaps among observable pairs.
  `review_run_overlap` and `review_job_overlap` separately intersect
  the final review interval on the landed pins with the CI run and
  actual job service. Merge intervals require two consecutive in-window
  landings, just as in ADR 0093.
- Compare each observed final-review completion with both CI completion
  proxies. The latest one identifies the measured limiting gate. Without
  a final-review timestamp, withhold this inference. The time from that
  gate to merge request and the time from FIFO eligibility to reservation
  are candidates for investigation. Additional constraints can explain
  either interval. Keep platform queue delay, necessary predecessor wait,
  missing work and candidate idle time distinct. Nested or simultaneous
  measurements cannot be added to predict wall time.
- For observed adjacent landings with both initial review handoff and
  FIFO reservation, separate seconds until the next draft exists from
  seconds it still needs for preparation after its predecessor lands.
  A ready draft contributes zero to both. The next draft being absent
  does not imply the whole queue was empty. These measurements may
  overlap the preceding main verification and cannot establish lost
  throughput. Keep them separate from eligibility-to-reservation delay.
- The ready inventory counts half-open intervals between reviewer handoff
  and merger pickup. It excludes already reserved work. Missing histories
  make the observed depth a lower bound and withhold ready-empty time.
  The independent open-PR census measures periods with no submitted work.
  After ten observed replenishment and adjacent guarded landing intervals,
  divide p90 reviewed arrivals gap by median integration interval, round up
  and cap at the existing 100-PR drain. Report slow supply separately.
  This estimate cannot create work or change ownership or drain policy.
- CI outcomes cover runs created in the interval. Report retries from
  attempt counters, retaining unfinished or canceled outcomes. Recovery
  needs a later successful run on that exact revision. Earlier overwritten
  attempts remain unknown. Preserve the conservative ADR 0093 denominator.
- A rolling guarded count gains a landing only when its main verification
  was observed successful, and loses it exactly 24 hours after landing.
  Count every complete whole-second window. Keep best, latest, worst and
  adjacent-day totals separate from arithmetic target intervals. Use
  `ci_targets` for the fraction of measured exact PR CI and post-merge
  latencies strictly below eight, six and five minutes. A short
  burst cannot demonstrate a sustained rate.

## Historical application

An offline projection at main `71da7afe113efd3905dfeeea6b300d4846015acf`
covered two days ending 2027-01-01 at 00:00 UTC. The adjacent windows had
40 and 38 landings, 15 and 38 guarded. The best complete rolling guarded
window reached 51. The open-PR census measured 16,452 seconds without
submitted work. One implementation prefix was available among 83 pulls
overlapping the window, so the historical ready depth remained unknown.

The selected final and main jobs for PRs 109 through 115 supplied 21
job observations. Six consecutive pairs had no simultaneous service.
Cumulative runner queue delay was 38 seconds. Median head, proposed merge
and revision service measured 572, 634 and 501 seconds respectively.
Two jobs restored verified objects. Nineteen compared fresh objects.
Of seven jobs with an explicit observed cache attempt, five compiled.
No comparison fallback or diagnostic pressure wait was observed.
These samples do not establish the rate of subsequent implementations
or prove compliance with any release requirement.

## Migration to W effort reporting

Use `linura-verify.pipeline-capture/v2` for current observations. The
`timings` entries may include an optional [effort](0109-obligation-priorities.md#record-observed-effort)
projection. Keep the three literal lines together with their original
spelling. Each entry uses either W1–W7 or the historical effort letters.
The v2 reader maps the latter before summing primary durations. It retains
unknowns and counts each handoff once. Keep the original capture for
rollback. A v1 capture with no effort fields still produces its original
report shape.
