# 0148 · Shared-view source correspondence

## Decision

[ADR 0044](0044-shared-views.md) describes the A9 shared loan model.
[ADR 0128](0128-view-program.md) already binds the full Rust source
and checks its projection in Lean. Keep those controls. Correctness at
the requested owner position is stronger than observing that a read
returns the byte just written. A writer and reader that both silently
select byte zero can agree at the wrong position.

## Source and consumer

Use the [bounded parser](../../tools/view_program.py) that projects the
complete [safe Rust wrapper](../../profiles/borrow/views.rs). As it
consumes the primary fixture, record the starts of the loan type,
acquisition signature, checked addition, slice selection, subloan,
read, consuming release, update signature, checked mutable get and
assignment. The [location map](../../tools/shared_view_source_map.py)
checks the reviewed spelling at each position. It binds the full digest,
the projected fields, ten one-based line and column pairs, and zero-based
half-open byte ranges of the actual read and write operands.

Include the map in the flat replay subject with the parser and mapper.
The derived record is data. Only real files participate in checkout
revalidation. Derive a coupled control from both operand ranges and
compare the complete original and modified modules. Keep all fourteen
existing programs, including the equivalent forms and borrowed receiver.
The new program must be refused by the same Lean acceptance predicate.

## Linked property

For any accepted projection, live owner with no outstanding loans,
representable length and in-bounds index, [readAfterWrite](../../lean/ViewProgram.lean)
composes the exclusive update, reacquisition and read results.
Reacquiring the whole owner exposes the written value at the requested
position and preserves the previous byte at every other position.
Audit the theorem with the existing propositional extensionality limit.

The [Rust witness](../../tools/view_cases.rs) updates each nonzero index
of a four-byte owner separately, reacquires it and checks every read
and every owner byte. Three accepted programs preserve the neighbors.
For the coupled fault, reading at the requested index still yields the
written value. The owner changed at zero, and every read yields byte
zero's value. Both optimization levels must expose that discrepancy.

## Reproduction and limits

Run `python3 -IB tests/test_shared_view_source_map.py` and
`python3 -IB tests/test_view_program.py`. Use `make check` for Lean,
the full 24,400 flat and 15,170 nested histories, lifetime diagnostics
and all fifteen source projections and Rust controls. The original source
mutations cover unchecked extent addition, substituted slice selection
and a missing update.

The theorem concerns the typed program. Token extraction, library
semantics, arithmetic bounds, compiler fidelity and host remain trusted.
The location map is specific to the reviewed fixture. A11 caller return
order, mutable registries, general lifetime inference, panic and unwind
behavior, concurrency and production qualification remain separate.
