# 0154 · Locate the first blocked nested descent

## Decision

The [D6 bound](0081-sequence-frames.md) identifies the peak number of
suspended suffixes needed for one complete report. A caller of
`bounded::parse` with an insufficient budget sees only `None`.
A decoder fault and a refusal to enter a child must remain distinct.
Add [`bounded::diagnose`](../../profiles/frames/bounded.rs). Keep
`parse` as its optional projection and retain every earlier comparison.

When a positive-depth header would exceed the available slots, stop
before saving the suffix. Return its absolute header offset, remaining
depth and the required capacity for that descent. No partial field
vector escapes. An empty child still needs a slot. Malformed fields
return their complete diagnostic when reached. An earlier error
suppresses the entire unvisited suffix.

For `00 00 04 00 02 00 fe ff` at depth two, a zero budget stops at
offset zero. One slot admits the empty child and its next sibling.
It blocks at offset four with remaining depth one. Two slots reach the
length overflow at offset six. The local requirement can be smaller
than the peak for the complete traversal.

## Proof and correspondence

The [model](../../lean/FrameLimit.lean) works over the genuine report
from the [nested scanner](0055-field-sequences.md). At root depth
`D` a header with remaining depth `k+1` needs `D-k` slots to descend.
A leaf needs none.

* `fits` and `allows` characterize absence of a refusal by the peak
  bound and the original budgeted grammar.
* `earliest` decomposes the report into an affordable prefix, a
  specific unaffordable field and the remaining suffix.
* `saved` shifts the test under one suspended parent. `nextSlot`
  proves by induction on the grammar that the first refused field
  always needs exactly one additional slot. A depth count cannot
  jump past the next slot in a genuine traversal.
* `location` supplies original input provenance and a lower bound
  on the complete report's peak. The [buffered caller](../../lean/BufferedScanner.lean)
  preserves this result on the current published bytes. Once full,
  further rejected pushes cannot change the first refusal.
* `projection` connects the approved failure branch to this test.
  The [source projection](../../tools/frame_limit.py) admits only
  the reviewed Rust bytes and four individually changed controls.
  It restores each changed operation and requires the complete
  pinned spelling before interpreting it.

The model examines a complete report to characterize the first
refusal. The Rust loop stops at the refusal. Trust the closed
projection, the Rust loop outside those operations, standard library,
compiler and host. No physical stack byte, allocation or timing bound
follows. Keep L6 diagnostics separate from qualification and admission.

## Replay

Run `python3 -IB tests/test_frame_limit.py` for the protocol and
`make check` for the full offline experiment. The [driver](../../profiles/frames/refusals.rs)
tries each capacity from zero through the exact peak. Compare the
[Lean transcript](../../lean/FrameLimitTests.lean) and Rust checked
arithmetic at optimization levels 0 and 3 against an independent
sweep of absolute payload ends. Audit Lean roots with only
propositional extensionality allowed.

Across 16,203 messages require 3,590 blocked descents, including
1,636 at nonzero offsets. The first accepted capacity must reproduce
the entire original report. Delay the guard by one, return the payload
offset, return child depth and omit the requested slot separately.
Require five distinct transcripts, with only the original projection
approved. The I1 `frames.blocked` record pins these programs, cases and
194,946-byte comparison to `frames.stack`. Keep the original one-short
refusals and the [buffered comparisons](0132-buffered-budget.md).
On every buffered build, compare each refusal against the first
corresponding header from the independently traversed views.
