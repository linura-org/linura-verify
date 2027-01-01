# 0135 · Measure engineering outcomes across landed changes

> **Current cross-reference.** [ADR 0151](0151-review-events.md) specifies how I15 reads both complete I16 review records. Keep the historical format and the original observations intact.

## Decision

Extend [I15 pipeline reporting](0103-pipeline-latency.md) on the same
first-parent history, job inventory, cutoff and [W1–W7 records](0109-obligation-priorities.md).
Count a distinct scoped obligation when its prerequisites, observations
and all contributing landings are accounted for. A PR can contribute to
several outcomes. A reusable capability can appear on several paths.

This is an optional diagnostic. Neither PR text, a digest, a timestamp,
a measurement nor an asserted classification authenticates evidence.
The trusted collector must inspect the original records and independent
decisions before projection. Retain the source snapshots separately.
The repository reader belongs to the existing checker inventory. Rebuild
the affected identities and follow the [migration procedure](0010-local-trust.md#migration-and-evaluation)
for historical evidence. Nothing here authorizes review, integration, replay reuse, qualification
or a change to the workload. No new required check or scheduled job.

## Reproduce

Use the trusted, fixed checkout and bounded private exports described
in [ADR 0093](0093-throughput-windows.md). Retain the same five files,
`pipeline.json`, the pinned reader and capture cutoff. The following
commands run offline.

```sh
python3 -I -B tools/throughput.py --pipeline "$main" "$end" "$days" "$directory"
python3 -I -B tools/throughput.py --efficiency "$benchmark_sample"
python3 -I -B tests/test_engineering.py
```

[The tests](../../tests/test_engineering.py) include a complete synthetic
capture and checks for shared work, missing correspondence, corrections,
stale pins, failure, duplicated records and incompatible old readers.
Use `make design` for the integrated diagnostic tests and `make check`
for repository verification. Roll back by using the earlier reader with
its original export. Never rewrite historical projections. Unmodified
v1 and v2 inputs retain their original formats and reports.

## Optional capture

Use `linura-verify.pipeline-capture/v3`. Preserve v2's `main`, `end`,
`timings`, `runners`, `profiles` and `forecasts`. Add two arrays,
`engineering` and `obligations`. Use empty arrays for unobserved data.
The same input and array bounds apply. Keep all raw comments, identifying
paths, private source and logs out of the projection. No online lookups.

Each engineering row covers one in-window landing.

| Field | Observation |
| --- | --- |
| number, head, parent, landed | PR number, final submitted SHA, exact main parent and squash commit SHA |
| kind | One of implementation, correction, infrastructure, documentation, experiment or qualification |
| findings | Distinct review findings through this landing, including resolved findings, or null |
| regressions | Confirmed regressions attributable to this landing as of capture, or null |
| verification | Exact observation below, or null if incomplete |

A zero means an observed absence. Collect findings once across review
passes. A failed job by itself establishes neither a finding nor a
regression. Repairs use completed repair handoffs in the existing timing
history. Counts show the observed denominator separately.

For `verification` include `pr_run` and `push_run` IDs with their full
[I10 runner captures](0090-runner-capacity.md). Include `proposal` with
the merge-role job ID `job`, tested proposed commit `sha`, ordered
`parents` array of parent and head, and checked `tree` SHA. Retain the
tested proposal from the CI checkout while available. The [reader](../../tools/engineering.py)
checks this projection against the jobs, guarded window and tree of the
actual landing. It cannot reconstruct an expired test merge from a PR
number. The collector owns the binding from the tested SHA to its tree
and parents. Include the three actual CI `checkouts` under `verification`.
Each object contains the job ID `job`, checked commit `sha` and `tree`
SHA. Require the exact head, tested proposal and landed main commit in
their respective jobs. All three trees must equal the integrated tree.
A missing run link on an archived PR can be covered by these observations
and the recorded parent and I16 pins. A contradictory base still fails.
Different landings cannot share one proposed commit because its ordered
parent pair is fixed.

Include `review` as the unmodified positive JSON result of the existing
[I16 review diagnostic](0091-independent-review.md) on that exact head
and base. Capture it during integration. The diagnostic checks the live
Bot and App records. A historical projection cannot recreate that check,
detect a subsequent deletion or authenticate a collector. The review
timestamp must fall within the final observed review cycle. Missing or
superseded evidence cannot complete an outcome. Contradictions invalidate
the projection. Preserve failed attempts in the underlying run inventory.

Each obligation row records one technical result, regardless of how many
PRs or milestones were involved.

| Field | Observation |
| --- | --- |
| key | Stable obligation name, independent of title, PR number or primary milestone |
| scope | SHA-256 of the fixed requirement, support matrix and observation semantics |
| milestones | Distinct current milestone IDs from the [canonical inventory](../../ROADMAP.md#identifier-inventory) |
| contributors | All contributing engineering row numbers, oldest first, once each |
| landed | Final contributor's landed SHA |
| completed_at | UTC time of observed completion after all required evidence and main verification, or null |
| requires | Nonempty list of all required facts, including gaps |

Each fact has exactly `kind`, `id`, `before`, `after`, `independent` and `change`.
Use a stable capability ID and the same scope wherever a fact is reused.
Names use lower-case letters, digits, dot, underscore, slash or hyphen,
start with a letter or digit and take at most 128 characters. For cases
and gates use the actual Q01–Q21 and V1–V7 identifiers. Use lowercase
64-digit SHA-256 identities or null for the three evidence fields.

- `after` identifies the observed result bound to the exact final revision,
  target and requirement. Use null for missing or inconclusive evidence.
  Never reuse a result or independent receipt across revisions or scopes.
- `before` identifies a separate baseline showing the precise prior gap
  or wider assumption. Without this, never claim a new capability.
- `independent` refers to separately authenticated evidence for that same
  scope. Require it for independent reproduction, qualification cases and
  validation gates. A final code review alone cannot satisfy them.
- `change` is null when the delta is unknown. Use `introduced` only with
  evidence of prior absence and newly supported behavior, `modified` for
  a change to an existing capability. Both require distinct before and
  after evidence. Use `modified` for confirmed assumption reductions.

Kinds are `implementation`, `model_proof`, `rust_construct`, `semantics`,
`source`, `native`, `physical`, `real_rust`, `end_to_end`, `reusable`,
`assumption_removed`, `assumption_narrowed`, `reproduction`, `case` and
`gate`. Require both baseline and result for an assumption change.
Use [J16 coverage](0067-proof-coverage.md) with its exact required goals,
open bridges and exclusions for proof and correspondence observations.
Use [J17 trust paths](0068-trust-paths.md) for narrowed or removed
assumptions. Retain shared dependencies and all residual assumptions.
A finite test or a model theorem cannot establish checked Rust mapping.
For `real_rust` require a verified real implementation with its recorded
[experiment scope](../research.md#experiment-record).

## Interpretation

The reader uses Git's added and deleted text lines per squash without
rename inference. Binary files count separately. File categories are
descriptive. Lean file counts never establish proofs. Size carries no
score or threshold. Historical windows with no observations still have
Git statistics. Findings, exact reviews and outcome completion stay unknown.

Separate observed exact merges from the existing guarded window. Count
a merge only once its own successful main check is visible. Report
serialized time from reservation through successful main verification.
Runner service sums the three matched jobs once, including overlap.
It measures successful job occupancy, excluding unrelated runs and queue
time. Do not equate it with processor time or total billed consumption.

Count completed obligations by observed completion time in adjacent
24-hour intervals. Count a verification when an implementation or correction
contributes a distinct scoped model proof, source, native, physical,
real Rust or end-to-end guarantee. Within one landing, credit only
maximal completed guarantee sets. A diagnostic using a strict subset
cannot add a verification even if it is recorded earlier. An incomplete
superset cannot suppress a completed guarantee. Among eligible outcomes,
process completions chronologically. For equal timestamps process larger
guarantee sets first, then stable keys. Count a set only when it contributes
at least one guarantee that has not already been credited.
Reproduction, cases and gates remain distinct independent observations.
Keep implementation, corrections, infrastructure, documents, experiments and qualification separate by the closing contribution.
The capability inventory counts each scope, kind and ID once, with a
separate distinct ID count across scopes. Repeating a milestone earns
no credit. Missing history, out-of-window contributors and mixed scopes
must never be filled by inference. Omit an unresolved historical
obligation and disclose collection limits. No complete scope denominator
or roadmap finish date follows from the sample.

A shared contributor's time cannot be divided by counting goals.
Withhold per-obligation cost if attribution is ambiguous. Withhold active
seconds if any contributing author timing is unknown. Other measured
effort remains visible under its primary W category.

The separate `--efficiency` command reads one [I1 sample](0013-replay-measurements.md)
from its matching workload. It reuses the [I2 validation and paired
edits](0096-paired-graph.md), showing suite processor time, elapsed time,
peak process RSS and full minus selective observations per A4 edit.
Preserve negative differences. Keep setup and synthetic hash work separate
from kernel callbacks. These measurements do not establish end-to-end
speedups or the 100–200+ substantial verified PRs per day capacity target.
