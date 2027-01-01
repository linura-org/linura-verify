# 0150 · Observe the durable suffix and reader after every interrupted rollback

## Question

Can the six [E5 endpoints](0047-prefix-recovery.md) distinguish every
failure during recovery? Consider an empty log with one durable byte
`[0]` and no publication. With trim budgets `[0, 1]`, a reader that
ignores the watermark on the first attempt exposes the byte. By the
second interruption the byte is gone. Both implementations have the
same initial disk and reader, last interrupted disk and reader, recovered
disk and twice-recovered disk.

Keep those checks. Add an [X5 comparison](0065-specification-mutations.md)
that records both observations at **each** interruption, including
attempts with zero fuel. The comparison asks which schedules expose
each fault. An implementation with one detected violation is already
incorrect on the corpus.

## Model and implementation

The [Lean model](../../lean/RecoveryTrace.lean) reuses the E5 disk,
watermark, trim and restart. For any record type and finite schedule,
`atCrash` locates a chosen observation independently of later attempts.
For correct recovery, `perCrash` establishes the unchanged reader and
the remaining suffix length after the work done so far. The two faults
affect different facts.

- Expose the durable array on zero fuel. With any pending suffix,
  `exposes` proves that this immediately changes the view.
- Ignore a one-record budget. With any pending suffix, `skips` proves
  that the durable state immediately differs. Even so, `hiddenAtFinish`
  proves identical complete recovery for every schedule.

The audit permits only propositional extensionality, including the
`hiddenRead` and `hiddenTrim` witnesses. [Rust](../../profiles/recovery/log.rs)
implements the ordered append cut, publication check, reader, in-place
truncation and repeated finish on an in-memory vector. The
[caller](../../profiles/recovery/corpus.rs) saves the pair before the
next mutation. Compare the original with both isolated changes and their
combination. Skipping work must leave the requested budget unchanged for
the reader. The [Python oracle](../../tools/log_adequacy.py) independently
slices the initial data using cumulative work. Cross-check the original
projection with the existing record-by-record pop oracle.

## Reproduction and limits

Run `python3 -I -B tests/test_log_adequacy.py` for the
[controls](../../tests/test_log_adequacy.py), `make check` for Group 7
and `make benchmark` for the [I1 record](0013-replay-measurements.md).
Use the repository pins on Linux x86-64 GNU with Rust edition 2024,
checked arithmetic and optimization levels 0 and 3. Keep the
`Recovery guarantees` output and `spec.recovery` with the three
`log.*` measurements. Each Rust transcript and the Lean stream must
match the expected bytes in order. Preserve failed attempts separately.

Each row covers the same 1,302 schedules with 3,312 interrupted steps.
Counts are distinct schedules per row. Durable and visible failures can
overlap. Hidden counts disagreements that the six endpoints miss.

| Implementation | Full trace | Endpoints | Durable only | Visible only | Hidden |
| --- | ---: | ---: | ---: | ---: | ---: |
| Original | 0 | 0 | 0 | 0 | 0 |
| Expose on zero | 312 | 81 | 0 | 312 | 231 |
| Skip one | 468 | 246 | 468 | 0 | 222 |
| Both | 504 | 282 | 468 | 366 | 222 |

Trial 26 (zero-based) is the example above. Trial 27 uses the same disk
and budgets `[1, 0, 0, 2, 0]`. Skipping the first trim leaves a byte that
the fourth attempt removes. The combined fault also exposes that byte on
the intervening zero budgets. The measurement retains the first schedule
and both traces for each distinguishing comparison.

Ordered durability and atomic publication remain premises. The Rust
comparison depends on the compiler, runner, input encoding and observations.
It establishes neither general Rust correspondence nor real storage
durability. The experiment has no role in evidence-store recovery,
admission or release qualification. Independent reproduction remains open.
