# 0077 · Account for retries and unresolved proof searches

## Decision

Use the [H5 evaluator](../../tools/h5.py) to compare serial searches against a
separately frozen plan. Count each assigned goal once, including timeouts,
unsupported inputs, errors and exhausted retries. Count the cost of *every*
attempt. Reject mismatched budgets, incomplete goal coverage, changed outcomes
for the same replay and missing strategies even if every submitted record
agrees. Keep these diagnostics outside replay and release decisions.

## Reproduce the calibration

Run `make check` with the [pinned tools](../../CONTRIBUTING.md#local-checks).
Inspect the raw I1 sample and the `H5 calibration` line. Use `make benchmark`
for the [repetition protocol](0013-replay-measurements.md). The
[adapter](../../tools/h5_calibration.py) consumes the existing
[H1](0032-frozen-goals.md) experiment. It derives the checker from the local
consumer files and binds the ordered roots and polarities. One goal here
is one packet containing two proofs and a refutation. No per-root timings
are inferred.

| Path | Expected observation |
| --- | --- |
| Authored export | One check of the M0 baseline packet. Its digest and byte count match cold replay. |
| Scripted assembly | A kernel rejection and a forbidden axiom precede the successful third packet. Keep the two failed attempts in the totals. |
| Producer removed | Both packets check again in fresh consumer processes. Link each confirmation to its own successful packet and policy. |

For each path, take the wall time of its H1 search phase plus its separate
producer-free confirmation. Each has a 120 second limit. H1 retains its
three-attempt and 2 MiB proposal limits. The nested export and check phases
give the per-attempt work. Charge confirmation to the final attempt, including
repair totals if it was a retry. The difference between chain time and nested
work is overhead. Do not sum nested timings again. Replay time includes failed
checks. Shared compilation, directory cleanup, cold replay and the rest of the
suite remain outside these two measurements. A failed native control stops
the suite and leaves raw I1 diagnostics. It cannot produce a completed
calibration.

The two methods use the same authored lemmas on known inputs. The calibration
sets `held_out` to false, records zero model usage and leaves human effort
unknown. Export timing cannot measure authoring effort or independent proof
discovery. Search and repair remain the job of H1 and H2.

## A separate held-out study

Call `compare(records, expected=plan, replays=observations)` in Python.
Freeze the plan before collecting attempts. The
[tests](../../tests/test_h5.py) give synthetic examples and negative controls.
Run them alone with `python3 -I -B -m unittest discover -s tests -p test_h5.py`.

* Pin a sorted unique list of goal digests covering the exact subjects and
  changes, checker and contract digests, seed, `held_out=True`, two or three
  sorted strategies from `human`, `automated`, `ai`, and the same aggregate
  budget per strategy. Budget wall nanoseconds, submitted bytes, inference
  tokens and inference cost in millionths of a US dollar. Use integer counts
  below 2⁶³. Keep the price schedule and original bills with the study.
* Supply one record per selected strategy with the same plan, end-to-end wall
  time, separately measured human effort or `None`, and at most 256 serial
  attempts. Include coordination, integration and review in the wall time.
  Number attempts per goal from one without gaps. Only kernel, axiom and
  invalid-proof rejections permit a retry. A timeout ends that goal and stays
  in the denominator. Preserve the raw record when a run exceeds a ceiling
  and investigate separately before making matched comparisons.
* For every completed check, obtain the consumer's replay outcome with workers
  disabled. Key observations by `(checker, contract, goal, packet)` digests
  and supply `(reason, proof_bytes)`. Keep the consumer observations separate
  from the attempt logs. The evaluator checks agreement. Its caller owns
  replay, holdout selection, timing and measurement integrity.

Report all failed attempts by reason separately from final unresolved goals.
Show checked bytes alongside all proposal bytes, retry costs, median goal
work and exact per-checked ratios including failed work. With zero successes,
per-checked costs are undefined. Unknown effort is never filled with zero.

The host and measurement harness remain trusted for these diagnostics.
For the separate parallel calibration on known H2 inputs, see
[ADR 0106](0106-parallel-goal-accounting.md). No model adapter, measured
human baseline, stochastic repetitions or held-out H4 study is supplied. No productivity, qualification
or comparative performance claim follows.
