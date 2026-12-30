# 0042 · Compare the inputs within a single replay measurement

A single successful run can still mix timings for different images. Repeating that run with the same mix would pass a check that compares only repetitions. [I1](0013-replay-measurements.md) now checks the edges within each live sample before summarizing it or evaluating [budgets](0025-replay-budgets.md).

| Observations | Required agreement |
| --- | --- |
| A1 production and replay | Source subject and entry count |
| A1 replay to F1 and F4 | Packet and entry count across every lowering, control and replay that consumes them |
| F1 lowering to replay | A1 subject, local checker and complete stack image inventory |
| F1 to F4 | Identity of the stack files at creation and at consumption |
| F4 lowering, controls and replay | Local checker, machine images and stack inputs. Lowering measures every byte pair per entry and per control |
| A5 and A6 separately | Inventory size through replay, subject across corpus and replay. A5 also binds F3 mutations and replay |
| M0 cold replay to E1 | Exact packet used to prove the trace and reset control |

The [validator](../../tools/measurement_scope.py) compares shared fields only. An entry count must be a positive integer even when a Boolean would compare equal. The two compiler passes have distinct checkers. Corpus counts and Rust device fingerprints without a second observation receive shape checks only.

## Reproduce

Run `make check` with the pinned tools. Locate the stack and machine identities in the raw sample. The [regressions](../../tests/test_measurement_scope.py) also run under `make design`. They replace all F4 stack observations together while keeping F1 unchanged, switch a single machine image, and omit each required phase. Every change must prevent comparison.

These diagnostics assume an honest local harness. A consistent fabrication can satisfy all the equalities. The offline consumer never imports the validator. Retain the original raw logs and record the changed workload before comparing costs. No benchmark authenticates a result or authorizes release.
