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

The [audit](../../tools/allocation_provenance.py) replays a tuple of 1–4,096
events. Each tuple names the operation and a 1–64 byte printable ASCII
object with no leading or trailing whitespace. Names cannot be reused.
Only `alloc` and `realloc` take a positive unsigned 64-bit size. Only
`release` takes an alias kind or `owner`. The two borrow operations and
`write` take no extra argument. These bounds describe the model only.

One increasing generation counter covers the entire trace. Shared aliases
are counted per object. A trace may end at any valid prefix. The returned
map includes released objects so callers can distinguish terminal states.
Events refer to the current generation by name. Extra generation tags are
rejected. Detecting a stale pointer or a repeated release of one particular
shared handle requires an independent mapping from handles to generations
and aliases. This model cannot establish those facts.

The [positive corpus and controls](../../tests/test_allocation_provenance.py)
cover allocation, shared inspection, exclusive mutation,
release, reallocation and final owner release. Negative controls cover shared
then mutable, mutable then shared, use after release, reallocation with a live
alias, double release, conflicting owner release, shared writes, repeated
mutable borrows and ignored generation tags. These regressions check a
finite model. They cannot establish claims about arbitrary Rust programs.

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
