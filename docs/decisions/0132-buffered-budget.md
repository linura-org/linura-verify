# 0132 · Check continuation budgets after buffer publication

## Decision

Apply the [D6 slot criterion](0081-sequence-frames.md) to the report
produced by the [buffered scanner](0124-buffered-scanner.md). Rejected
bytes can complete a nested field or add deeper siblings if a caller
accidentally scans the offered batch. In either case the resulting slot
threshold can be wrong even when both parsers agree on that batch.

For an accepted [pipeline](../../lean/BufferedScanner.lean), an arbitrary
initial buffer and any subsequent pushes, `budget` proves that the
post-scan filter returns the whole report exactly when the bounded
grammar derives its fields, cursor and fault. It refuses precisely below
the peak. The required number of slots is at most the smaller of the
declared depth and half the published byte count, rounded down.
`fixedBudget` preserves this verdict and the report under every suffix
offered to a full buffer. Audit both roots with the same transitive
propositional extensionality allowance.

## Checks

The [Rust replay](../../profiles/buffered/replay.rs) runs the existing
[bounded parser](../../profiles/frames/bounded.rs) on the selected slice
at that upper bound and at the observed peak. Require the exact fields,
fault and cursor of the recursive scanner. Refuse one slot below every
positive peak. Independently sweep absolute payload ends in the
[Python oracle](../../tools/buffered_scanner.py). Include empty children
and stop at the first fault. Bind the frame sources and the augmented
transcripts into `sequence.buffered` and check the `frames.stack` subject.

Run `python3 -I -B tests/test_buffered_scanner.py` for the
[regressions](../../tests/test_buffered_scanner.py) and `make check`
for Lean and Rust replay at optimization levels 0 and 3. Of 16,243
batches, 989 require at least one slot. Among those, 893 end in a fault
and 362 reject at least one offered byte. Scanning the attempted input,
reading spare storage and overwriting a full buffer change respectively
1,004, 23 and 120 peaks. Keep the full transcript comparisons separately.

Logical slots count suspended suffixes. The filter checks a report after
parsing. Neither it nor the bounded Rust comparison limits physical
stack consumption, proves Rust translation or qualifies the implementation.
The existing extraction, compiler, host and observation assumptions remain.
