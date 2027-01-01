# 0145 · Bind scoped reborrows to the reviewed Rust source

## Decision

The A11 reborrow experiment already compares the Lean model, a Rust corpus and
compiler lifetime controls, but the Rust wrapper is consumed as an opaque byte
input. Add a checked source map for the real `profiles/borrow/views.rs` and
invoke it from the existing `span_reborrow` campaign before the source bundle
is hashed.

The map binds the safe `Loan` wrapper's checked parent acquisition, relative
subloan, borrowed read, consuming release and exclusive owner update. It
rejects wrapping arithmetic, mutable replacement of the borrowed parent,
wrong read index and changed update semantics. The campaign includes the map
implementation in its source identity, so changing the checker or bypassing
the call changes the measured subject.

## Evidence and limits

Focused adversarial tests read the real Rust profile, mutate each obligation,
and exercise the mapper's bounded method spans. The existing 15,170-case
vertical replay, Rust debug/optimized comparison and five compiler controls
remain required on the hosted pinned toolchain. This correspondence does not
prove general Rust lifetime inference, compiler correctness, unsafe absence
beyond the checked source, concurrency, pointers, or release qualification.
