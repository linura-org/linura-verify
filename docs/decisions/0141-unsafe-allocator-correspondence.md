# 0141 · Bind the unsafe allocator meter to D5 windows

## Decision

B8/D5 needs a source boundary for the one intentionally unsafe component in the
allocation experiment. The adapter in `tools/unsafe_allocator_map.py` maps the
real `profiles/allocation/meter.rs` `GlobalAlloc` implementation and checks that
each callback forwards the caller's exact pointer, layout and size to `System`,
records the correct counter with sequential ordering, and preserves the
reallocation release rule. It also binds the six-counter byte-window contract
used by D5 observations.

The mapping rejects altered forwarding, relaxed counter ordering, missing
release accounting, wrong deallocation and missing snapshot delta conversion.
Its window validator rejects non-byte or incomplete records and exact-field
mismatches. Tests use the actual repository source and mutate each essential
contract to demonstrate a changed or rejected result.

## Limits

This is a finite source-to-observation correspondence check. It does not prove
Rust's `GlobalAlloc` safety contract, pointer provenance, allocator behavior on
all targets, allocation failure, panic behavior, memory bounds or release
qualification. The existing D5 native trials, controls and hosted checks remain
mandatory. The mapper gives no authority to run unreviewed unsafe code or to
interpret a zero callback count as a general allocation guarantee.
