# 0168 · Replay the consumer’s complete scanner obligations

## Why a cold selection

The [buffered scanner](0124-buffered-scanner.md) checks a matrix of
programs in a larger experiment. Running that matrix cannot demonstrate
that an independent invocation selected the same source, assumptions and
theorems. For example, a consumer that checked grammar alone would miss
changes to the continuation requirement.

Extend [J12](0031-statement-construction.md) through one fresh
[group 8 job](../offline-schedule.md). Keep the original eight consumers,
the arithmetic planner comparison and the scanner matrix. The new job
uses the actual R0 plan, separate Lean working directories and one fresh,
archive-verified interpreter. It cannot consume producer modules, cached
proof objects, previous verdicts or submitted executable code.

## Reproduce

From the repository root with the [pinned tools](../../CONTRIBUTING.md#local-checks)
already available, write the plan to a private regular file outside the
checkout. Review the file, including the assumptions, before replay.

```sh
work=$(mktemp -d)
python3 -IB tools/cold.py --j12-plan > "$work/selection.json"
python3 -IB tools/cold.py --j12-replay "$work/selection.json"
python3 -IB -m unittest discover -s tests -p 'test_cold*.py'
```

The [consumer](../../tools/cold_selection.py) rebuilds the plan locally
and compares canonical bytes. It never uses the file to choose modules,
commands, paths or a weaker specification. Changed inputs require fresh
review. Replacing the reviewed plan with the result of a new planning
invocation would defeat this check.

## Evidence

* **R0.** Reconstruct each entry’s mapping and contract and compare
  the typed request, ordered projections and cases with the actual
  planner. Of 36 cases, 26 withhold the projection. A one-byte change
  in each request frame leaves well-formed transport but makes the
  digest unavailable for that request. A malformed record or failed
  tool is an execution failure. The separate R0 kernel replay remains
  mandatory.
* **A13, A14 and B2.** Stage the original field decoder, nested scanner,
  fixed buffer and published-input selector. Type-check them together
  under Rust 2024 on the pinned Linux target. Reuse the four existing
  projections. The [Lean selection](../../lean/BufferedScanner.lean)
  requires storage, decoding, nested report, filled-buffer stability
  and continuation bounds, in order. An accepted selection discharges
  every corresponding proposition. The transitive axiom audit allows
  only propositional extensionality.
* **Controls.** The original selection passes. All five single omissions,
  reversal, duplication and four changed implementations must fail. The
  changes reverse byte order, shift nested offsets, expose unused slots
  and select attempted input. The ordinary Rust differential experiments
  still exercise execution and error cases separately.
* **I1.** Bind the cold phase to the actual R0 plan and the current
  scanner statement, including source, configuration, projections,
  proof dependencies, selected goals and assumptions. Compare the same
  counts and identities under serial and concurrent scheduling.

## Limits

This experiment adds a fresh invocation for existing projected functions,
without expanding R0 or authorizing admission. It relies on reviewed
Python extraction and statement transport, the module wrapper, digest
implementation, compiler, host, standard library, successful allocation
and adequate stack. The checker reads trusted repository proofs. The
source boundary remains limited to the four reviewed projections.
The report gives no independent-host reproduction or physical guarantee.

Removing this extension would require reverting the group 8 job and its
matching phase validation, CLI, proof selection and tests together.
Retain all earlier consumers. Recompute the workload identity on either
change. Do not copy measurements between the two inventories.
