# 0145 · Check explicit scoped reborrow returns in the Rust caller

## Decision

[A9 and A11](0128-view-program.md) already project the real Loan methods
and check their meaning in Lean. Reuse that parser and its compiler
controls. The [caller](../../profiles/reborrow/corpus.rs) has a separate
obligation. Its observed bytes cannot distinguish a consumed wrapper from
one whose last use ended the borrow without an explicit return.

The [adapter](../../tools/reborrow_source_map.py) checks the wrapper through
the existing grammar, fixes the exact caller bytes and locates four explicit
returns. Grandchild and child must return before creating the sibling.
Sibling and parent must return before updating the owner. Missing acquisitions
supply no handle. There are four possible depths because each acquisition
requires its parent. The sibling repeats the child request on that parent.

[ReborrowReturns](../../lean/ReborrowReturns.lean) proves that a valid
scoped loan path reaches a requested ancestor path by explicit returns
exactly when the calls consume the corresponding prefix in order. This
uses the actual A11 finish operation and validity theorem. The transitive
axiom check permits only `propext`.

## Reproduction and limits

Run `python3 -IB tools/reborrow_source_map.py .` for the diagnostic map and
`make check` for the replay. Group 7 checks both return boundaries for all
16 omission masks at four acquisition depths. Only the complete caller
meets both obligations at every depth. Rust opt 0 and 3 run all four
single omissions. Each produces identical bytes to the baseline on all
15,170 scoped histories. The original flat and scoped lifetime controls
and 14 wrapper variants remain mandatory. The `reborrow.returns` measurement
binds the caller, model, input, variants and decisions to the scoped run.

The explicit-return protocol is stricter than Rust non-lexical lifetimes.
The omitted calls are valid Rust. This experiment trusts the closed source
projection, role assignment, host, libraries, compiler and harness. The proof
covers valid model scopes. It does not derive general Rust lifetime inference,
concurrency, pointer semantics or production qualification.
