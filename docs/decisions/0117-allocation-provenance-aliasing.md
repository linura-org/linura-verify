# 0117 · Bound allocation provenance and aliasing obligations

> **Scope.** This decision advances B5 and its D5 interface boundary. It is a
> finite diagnostic mapping, not a Rust borrow checker, an unsafe-code proof or
> production qualification.

## Decision

The audit represents each allocation by an object name and a monotonically
increasing generation. Shared and mutable aliases are tracked separately. A
mutable alias excludes all other aliases; a shared alias excludes mutation.
Reallocation is permitted only with no live aliases and increments the
generation. Owner release is permitted only after all aliases have been
released. Uses after owner release, double release, malformed sizes and
unknown operations are invalid traces.

The positive corpus covers allocation, shared inspection, exclusive mutation,
release, reallocation and final owner release. Negative controls cover shared
then mutable, mutable then shared, use after release, reallocation with a live
alias and double release. The controls are required regressions rather than
claims about arbitrary Rust programs.

## Evidence boundary

`tools/allocation_provenance.py` is a bounded checker used by tests and future
source mappings. It does not inspect pointers, allocator layouts, unsafe Rust,
drop behavior, or platform memory. `docs/decisions/0060-buffer-allocation.md`
continues to own callback observations. A future B5 implementation must bind
these events to exact source bytes and separately test the concrete allocator.
The result is diagnostic and cannot qualify S4, V1, V2, V4 or V7.

## Rejection and replay

All malformed traces fail closed. A consumer must preserve the complete trace,
the object identity and the generation in its evidence. Replaying only the
terminal dictionary is insufficient because it cannot distinguish a valid
release sequence from an invalid alias transition. The complete positive and
negative corpus is therefore the acceptance boundary for this model.
