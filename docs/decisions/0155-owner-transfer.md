# 0155 · Restore a rejected owner to its source buffer

## Decision

The original [B1 client](0126-owner-program.md) destroys returned
owners immediately. Real callers may need to retain a value, send it
elsewhere or recover after a full destination. Add a
[two-buffer client](../../profiles/transfer/movement.rs) over the
existing generic buffer with independent capacities and distinct mutable
references. On normal return it exposes three outcomes.

| Condition | Result | State |
| --- | --- | --- |
| Source empty | `Empty` | Both stores unchanged, including when the destination is full |
| Owner available and destination full | `Full` | Restore the rejected owner to its original position |
| Owner available and destination has space | `Moved` | Append the most recently stored source owner to the destination |

The source pop frees a slot before any attempted insertion. On rejection
the source therefore has room to restore the value. No owner should be
destroyed as part of this operation. Losing the owner and returning
`Full` can preserve the eventual number of destructor calls, so inspect
both occupied prefixes and destructor timing as well as the final log.

## Composition

The [projection](../../tools/owner_move.py) uses the B1 lexical and
binding checks for a restricted Rust caller. Check both receivers,
temporary owners, restoration, branch order and outcomes. Reject
shadowing, unmatched bindings, extra effects and unsupported forms.
The consumer also needs an accepted projection of the provider.
Replay the matrix of all twelve provider variants and seven callers.
Only the three approved providers with the original or consistently
renamed caller pass.

The [Lean model](../../lean/OwnerMove.lean) distinguishes an unrecognized
call or failed interpretation from all three ordinary outcomes.

* `correct` uses the extracted pop and push semantics. A failed
  destination push implies successful restoration. Both buffers
  represent the predicted owner lists, covering their sizes and
  every slot through the full capacities.
* `direction` allows either transfer direction and preserves the
  combined owners up to permutation.
* `history` composes any finite sequence of directions with normal
  left-then-right destruction. It gives the entire outcome sequence
  and final drop order. `exactlyOnce` proves that every initially
  distinct token is dropped exactly once. Audit all roots with only
  propositional extensionality allowed.

## Replay

Run `python3 -IB tests/test_owner_move.py` and `make check`.
For capacities zero, one, two and four on both sides, vary every legal
initial fill and every direction sequence through three moves. Add
three 32-step histories across capacities 127 and 128, including a
completely full pair with 255 distinct owners. The 1,818 histories cover
4,210 calls and 5,383 issued tokens. Keep the existing B1 and B4 campaigns.

The [driver](../../profiles/transfer/replay.rs) records outcomes,
physical iteration order, cumulative drops after each step and final
destruction. Each non-cloneable token owns a box. Compare the address
of every retained allocation with the original address after each move.
Check both pinned Rust optimization levels against an independent
stack simulation. Compare the [Lean transcript](../../lean/OwnerMoveTests.lean)
and require all expected changes separately.

| Single edit | Changed histories |
| --- | ---: |
| Rename the temporary consistently | 0 |
| Report a full target on empty input | 864 |
| Push back to the source on the first attempt | 1,305 |
| Destroy a refused owner | 563 |
| Report a successful move on rejection | 563 |
| Report an empty source after a move | 952 |

The I1 `ownership.transfer` phase binds the provider projection, caller
sources, inputs and all expected outputs. This L2 and L4 experiment
trusts extraction, the Rust library and compiler, the harness and host.
It assumes exclusive safe references and normal completion. Box
addresses are observations in a finite run. Raw pointer provenance,
allocation failures, general unwinding, panicking destructors,
production qualification and admission remain outside the claim.
