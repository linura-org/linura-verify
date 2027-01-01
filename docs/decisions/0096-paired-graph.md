# 0096 · Match an I2 control to each A4 source edit

> **Current cross-reference.** [X7](../../ROADMAP.md#identifier-inventory) uses this pairing to study scalability while I2 retains responsibility for the dependency measurements.

## Decision

Measure the [I2 selector](0014-dependency-scaling.md) on the same Rust
topology as four [A4 replay trials](0035-call-graph-replay.md). The original
synthetic trees, kernel checks, refusal and recovery experiments remain
mandatory. Never infer kernel work from node counts alone.

The [driver](../../tools/paired_graph.py) extracts the reviewed relay
crate before and after each edit. It keeps fact names, all ordered premise
roles and edges, disconnected functions, common context and both export
roots. Each local value becomes a single byte that changes exactly when
the corresponding value changes. Edge removal also changes the fact. The
experiment currently requires stable fact names on both sides.

A fresh I2 trial checks every fact as a root. Two independent full hash
evaluations determine which fact rows changed without consulting the
selector's reverse index. The actual selective callback must receive that
exact set with the complementary retained rows. The full callback receives
all seven facts and no retained rows. Require the complete rebuilt hash
observation to match. Intersect the affected set with the A4 exports and
compare with the actual selective kernel work on the same subject.

| Edit | Edges before → after | Affected I2 facts | A4 exports rechecked |
| --- | --- | ---: | --- |
| Private helper | 7 → 7 | 3 | charge |
| Shared helper | 7 → 7 | 5 | charge and refund |
| Remove private call | 7 → 6 | 2 | charge |
| Edit detached helper after repair | 6 → 6 | 1 | neither |

The detached edit changes the crate observation even when both previously
checked export tables remain reusable. Index corruption, a stale image
and repair have no matching source edit. Keep them as A4 controls.
A synthetic hash comparison cannot establish rejection or preservation.

## Measurement and validation

Run `python3 -I -B tools/paired_graph.py --preview` for untimed topology.
Run `make check` for the actual Rust and Lean comparisons. Save the JSON
portion of one complete [I1 sample](0013-replay-measurements.md) from
the same checkout and run `python3 -I -B tools/paired_graph.py SAMPLE.json`.
The [real workload reader](0086-real-workload-records.md) validates all
phases before the report compares callbacks. The graph validator reconstructs
each edit, subject, affected set and hash observation using the checkout,
the recorded driver identity and the reviewed compiler flags. It rebuilds
each submitted A4 batch from the edited crate and checks its exact encoded
size. Reusing all exports submits no packet. Missing, swapped or
inconsistent measurements fail the comparison.

The enclosing `graph` phase now includes control preparation. Each
`paired.<edit>` phase contains a fresh selective and full comparison
after seeding. Its two nested callbacks time hashing and reconstruction.
The report keeps their duration separate from the A4 callbacks and from
A4 invalidation. The full A4 path includes fresh extraction. A4 can
recheck a shared helper once per exported closure. Neither elapsed time
nor submitted functions measure proof complexity. Do not add nested
durations to their enclosing phase or extrapolate a throughput change.

## Trust and limits

Keep the checkout, compiler, host, timing source and collection process
under independent review. An internally consistent sample cannot prove
that a worker ran. These diagnostics add no admission path, cache permission
or release evidence. The graph driver and shared repository inventory
change checker identity. Follow the [local migration procedure](0010-local-trust.md#migration-and-evaluation)
for policy-bound evaluation.
