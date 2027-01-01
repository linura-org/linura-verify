# 0143 · Connect Rust guard cleanup to partial construction

## Decision

[B3 and B4](0069-partial-buffer.md) specify ownership at a cut.
[B1](0126-owner-program.md) interprets push and destruction on normal
client paths. Connect the [actual guard](../../profiles/cleanup/guard.rs)
to both. A correct buffer destructor cannot determine which local the
caller constructed last. If a staged local owns 3 and the slots hold
1 and 2, swapping declarations changes unwind order from 3, 2, 1 to
2, 1, 3. The cut, return value, owner set and release count are identical.

A second control claims completion after issuing the maximum signed byte
ID. Every original case agrees because its largest plan is eleven.
At capacity 254, total 255 and fuel 255, the faulty constructor declares
completion with 128 unissued owners. The reviewed caller fills the buffer
and returns owner 255 to the local. Both can clean up everything they
constructed. A log alone misses the premature completion.

## Interpretation

The [projection](../../tools/guard_program.py) reads eight sites in the
Rust client. It checks declarations, termination, the fuel comparison,
which side of the constructor to stop on, retention of staged and rejected
owners, transfer on unwind and guard destruction. Require each alternative
to occupy its exact site. After normalization the entire file must match
the reviewed caller. This keeps token issuance, snapshot, observer,
unwind payload, panic-state checks and explicit no-cleanup arm fixed.
Reuse the B1 parser for the actual imported buffer.

The [interpreter](../../lean/GuardProgram.lean) counts issuance upward.
For any starting store, planned values and remaining budget, the admitted
loop equals the B3 decreasing-budget definition at the same cut. Equality
and at-least comparisons agree because issuance reaches the limit one
step at a time. An interpreter failure is distinct from a full buffer,
which returns ownership.

For any capacity the client starts empty. Normal return and unwind run
the local destructor before the B1 drain. Abort lists obligations without
dropping them. An unknown exit supplies no account. The composed proof
preserves the exact cut and ordered account. Distinct planned identities
occur once across drops, outstanding debt and unconstructed suffix.
A byte-sized plan bounds the snapshot counts and combined drop and debt
length. The transitive axiom audit allows only `propext`.

The B1 definitions and their audit now live in
[OwnerKernel](../../lean/OwnerKernel.lean). The original
[entry point](../../lean/OwnerProgram.lean) imports them.
[PartialRecords](../../lean/PartialRecords.lean) shares the existing wire
format between the cut model and this client. Python predicts bytes
arithmetically. It shares neither the loop nor the Lean encoder.

## Reproduction

Run `python3 -IB tests/test_guard_program.py` for the
[extraction and evidence regressions](../../tests/test_guard_program.py).
Run `make check` with the pinned tools. Group 7 keeps the original B1 and
partial-buffer controls. The new `cleanup.correspondence` phase binds the
B1 projection, cleanup subject, extended driver, input, variants, decisions
and transcripts. Mixing subjects or retaining an old report fails validation.

Compare 1,280 original cuts plus 60 boundary cases. Include excess fuel,
interruption at 127, staging and rejection at 255, a fully initialized
255-slot buffer, and two unknown exit codes. Lean and Rust at optimization
levels 0 and 3 must match every predicted byte for all nine programs.

| Change to the caller | Cuts with different bytes |
| --- | ---: |
| Baseline or equivalent fuel comparison | 0 |
| Premature signed-byte stop | 40 |
| Reverse local declarations | 264 |
| Reverse the staging condition | 900 |
| Forget the staged token | 450 |
| Forget the returned token | 250 |
| Forget the local only during unwind | 174 |
| Forget every token during guard destruction | 580 |

## Limits

This is experimental B4 evidence for L2 and L4. Trust remains in the
closed source adapters, the logical token interpretation, Rust drop
scopes, the observer, compiler, host and standard library. The proof
assumes atomic construction and transfer, adequate resources, distinct
owner identities for conservation and nonpanicking destructors.
Runtime comparisons use actual controlled unwinding. Abort is simulated
with `forget`. No claims extend to general Rust drop glue, panics inside
operations, nested unwind, process termination, allocator behavior or
physical resource bounds. Admission, R0 and qualification stay unchanged.
