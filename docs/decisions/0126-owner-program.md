# 0126 · Check generic owner transfers and destructor order from Rust

[B1](../../ROADMAP.md#identifier-inventory) already has an
[owner model](0049-owned-buffer.md) and a finite destructor transcript.
Connect the [Rust buffer](../../profiles/ownership/owned.rs) to that model
through a separate projection. An implementation that returns the right
length but takes the wrong owner fails this obligation.

## Extraction

Reuse the [B2 scanner](0111-fixed-buffer-program.md) for capacity guards, positions,
limits and metadata compilation. The [adapter](../../tools/owner_program.py)
accepts private option slots, one element type parameter, one const capacity,
zero or one inactive test module, and a closed sequence of methods. Require
store before publication, return the rejected input without a write, take
before shrinking and iterate through the occupied prefix. Bind the input,
last index, returned option, iterator element and destructor argument by
name. Reject shadowed operations, unresolved uses and unrecognized effects.
Strings of simple ASCII words and spaces occur only in the inactive test
module. The build compares the exact source inventory and compiles every
trial with the pinned Rust metadata configuration.

## Interpretation

The [checked interpreter](../../lean/OwnerProgram.lean) separates failed
interpretation from a normal error returning ownership. It checks creation
at every capacity, proves the equality and at-least guards agree on valid
states and derives the same transfers as the existing model over arbitrary
elements. The iterator observes each initialized prefix slot in physical
order. Cleanup executes one more pop after the final live element.
Exhausting fuel cannot certify completion. The destructor log of the client
agrees with the model on arbitrary finite command sequences. With distinct
owner tokens, each issued or initially held owner appears exactly once,
including early exit. Audit transitive axioms through that conclusion.

## Reproduction and limits

Run `python3 -I -B tests/test_owner_program.py` for extraction and stale
measurement controls. Run `make check` for the kernel and Rust campaigns.
The baseline, reversed capacity comparison and renamed closure binding
must pass. Vary initialization, guard, store position, increment, decrement,
take position, shrink, iteration boundary and destruction separately.
All nine changes must fail. Preserve the existing runtime leak and exchange
controls. Record all decisions under `ownership.correspondence` bound to
the original model and Rust subject.

The interpreter trusts extraction, Rust library semantics and compiler
behavior. The client drops returned owners immediately and exits normally.
The proof counts distinct logical tokens. It does not cover panicking
destructors, allocation failure, general drop glue or unsafe storage.
No release profile or admission decision changes.
