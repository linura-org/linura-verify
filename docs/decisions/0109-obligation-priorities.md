# 0109 · Measure obligations and engineering effort separately

## Decision

Use [delivery order](../../ROADMAP.md#delivery-order) to select work across
the existing tracks. The [status generator](../../tools/repository.py)
checks the table and displays its current targets beside the design
inventory. The targets do not create an extra review or a scheduling gate.
They cannot change a queue position, authorize a change or discharge a
claim. Correctness, prerequisites and verification integrity take priority.

For each eligible change record the missing link and intended guarantee,
dependencies and existing owner, reuse beyond the first fixture, exact
sources and configuration, acceptance and rejection cases and remaining
qualification work. Identify one primary purpose for the change. Use
secondary labels to describe other contributions without allocating the
time twice. For example, a reusable Rust mapping for a parser with an
end-to-end demonstration and a new dataset has one primary purpose.

## Record observed effort

Add three plain lines to the PR body outside the pipeline timing bullets.
Use W1–W7 from the delivery table. Here the implementation advances
Rust correspondence and also contributes to composition and research.

```text
Primary effort W1
Secondary effort W2,W5
Active engineering seconds unknown
```

Write `Secondary effort none` for no other purpose. Use a positive integer
number of seconds only when measured with a foreground activity record
for the initial implementation through author handoff. Preserve that
record separately. Exclude routine tests and CI waits, review, repairs,
integration, idle time and unrelated work. If the time is unavailable or
cannot be separated, keep `unknown`. Active time, engineering complexity
and elapsed queue time are different observations. Never recover one by
counting changes or subtracting a presumed wait.

Use the [pipeline capture protocol](0103-pipeline-latency.md). On a
`timings` row with both initial implementation and author handoff events,
add an optional `effort` array of those three literal lines in that order.
Keep complete histories and the original head and base pins. Capture
each change only once. An absent projection stays unclassified. Reject
duplicate categories, malformed lines, stale pins or active time longer
than elapsed implementation. The collector is trusted for the original
projection and measurement. PR text authenticates nothing.

```sh
make status
make docs
python3 -I -B tools/throughput.py --pipeline "$main" "$end" "$days" "$directory"
python3 -I -B -m unittest discover -s tests -p test_pipeline.py
```

Use a trusted checkout and keep it fixed during capture. Save the planning
table with the captured inputs. Refresh a trailing one-to-seven-day window
after each handoff and review. Count initial handoffs in the interval
`(start, end]` including open work. Attribute the full measured effort
to that handoff, even if it began earlier. The `effort` section reports
measured seconds per primary purpose and shares **of measured seconds
only**. A zero share means none of those measured seconds were assigned
to the category. Unknown durations are never estimated. Report missing
classifications and missing or truncated histories alongside the sample.
The [pipeline report](../../tools/pipeline.py) retains guarded CI windows
and queue delay estimates separately. Neither can establish engineering
effort or an independent review.

## Historical effort and validation gates

Use `linura-verify.pipeline-capture/v2` for current exports. It preserves
the exact lines and accepts either an entirely historical tuple or an
entirely current tuple per handoff. A historical A, B, C, D, E, F or G
in the two effort fields maps to W1, W2, W3, W4, W5, W6 or W7 respectively.
The v2 report aggregates only the canonical keys. A secondary label
records participation without spending the time again. Reject a mixed
tuple, a partial projection, an unknown label or two observations of
one handoff. If capture stops before handoff, leave the projection absent.

A v1 capture with no effort rows retains the original report with no
effort section. The optional pre-migration v1 effort rows retain A–G
fields. A v2 report includes an effort summary even without observations.
A v1 reader must reject a W field. Keep raw exports, the original
planning table and the pinned version together. Roll back using that
complete snapshot and its reader. Never edit archived rows to make
a partial export readable. Regenerate a new report separately. Changed
source lines have a different snapshot digest even when totals agree.

The [roadmap inventory](../../ROADMAP.md#identifier-inventory) assigns
implementation ownership. I15 measures delivery. I16 tracks review
provenance. Neither determines when work merges. Run
`python3 -I -B tools/identifiers.py` for a diagnostic JSON index or
`make status` for its [human rendering](../../STATUS.md#identifier-index).
V1–V7 refer to the unchanged validation gate names. The v1 release
readers still require those names. Identification, collecting observations,
evaluating requirements and authorizing a release are separate steps.
Changes to the qualification document, M0 driver or R0 checker invalidate
their respective inventories and pins. Recompute them for the new inputs.

## Read the evidence

Use `make check` and retain the [proof coverage reports](0067-proof-coverage.md).
Each scoped report counts distinct required, submitted and matched
obligations. An unresolved prerequisite prevents a dependent from counting
as matched. Inspect open bridges, per-view gaps, exclusions, remaining
assumption keys and the exact scope. Do not pool unrelated targets or
treat a gap-free entry as a source-to-binary theorem.

For R0 only, count nonblank source lines in the complete single-function
units. Reconstruct the mappings and compare their exact bytes and
structure before counting. Keep the operation names, sites and local
bindings per entry. A fault site counts as a site even when an existing
safety proof excludes that fault. The source interpretation remains
trusted. No parser or buffer fixture gains correspondence by passing its
differential tests. Track reductions in trusted dependencies through the
[existing trust analysis](0068-trust-paths.md), including dependencies
still shared with the original implementation.

Use the [experiment record](../research.md#experiment-record) for
independently reproduced workloads and comparative findings. Preserve
missing or incomparable results explicitly. Keep [all cases and gates](../qualification.md)
open until independently reviewed evidence for the exact support matrix
is available. A planning row, coverage summary, CI run or research result
cannot stand in for that evidence.
