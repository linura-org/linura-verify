# 0167 · Return the unconsumed input after a buffered scan

## Decision

A transport must know which bytes it can release. With two zero bytes
already published and four slots, offering `01 00 61` and `01 00 62`
produces the same short-payload report, prefix and rejection count. The
[bytewise experiment](0124-buffered-scanner.md) never returns either
retry slice. [Whole-batch append](0163-whole-append.md) deliberately
refuses both offers without publishing anything.

The new [safe Rust caller](../../profiles/ingest/feed.rs) accepts as much
as fits, stopping at the first rejection. It scans the updated buffer
even after rejection. A syntax error describes the published bytes and
does not roll back a successful push. The report borrows the storage.
The remaining slice starts at the first unaccepted byte and borrows the
offer. An empty slice must still start at the correct address.

## Correspondence boundary

[Extract](../../tools/ingest.py) one function under Rust 2024 on the
existing pinned host. Resolve eight declarations and thirteen uses,
including const capacity, separate lifetimes, mutable receiver, immutable input, depth,
loop element and cursor. Only the closed imports, types, return roles and
fall-through loop are supported. Resolve local renames, direct or explicit
slice iteration, equivalent push outcome tests and optional local
bindings for the two results. Reject unresolved
names, shadowing, extra effects and unsupported control flow. This
projection checks the shape of the borrows. It does not derive Rust
lifetime soundness from first principles.

The [Lean consumer](../../lean/Ingest.lean) checks iteration order,
initial cursor, push argument, stopping arm, advancement, scan depth and
returned window against a consumer-selected contract. It requires the
existing [storage](0111-fixed-buffer-program.md) and
[decoder plus scanner](0119-linked-scanner.md) projections in that same
decision. Every audited root permits at most propositional extensionality.

For every valid initial state and finite offer, let `k` be the smaller
of free capacity and offer length. Structural recursion consumes at most
one list cell per iteration. The cursor ends at `k` and the loop attempts
exactly the smaller of offer length and free capacity plus one. It
preserves prior reads and stores each accepted byte in order. Discarding
all attempts after the first rejection leaves the whole modeled state
unchanged. Retrying a nonempty remainder on that full state consumes
nothing and preserves the report.

The report satisfies the entire grammar on the published view, including
nested offsets, error order and payload origins. [D6](0081-sequence-frames.md)
gives the exact continuation criterion for this report. Charge at most
three buffer events per attempt and eight events per visible byte plus
one for parsing. Exclude initialization, iteration overhead, allocation,
compiler transformations, runtime and physical stack use.

## Offline checks

Run `python3 -IB -m unittest discover -s tests -p test_ingest.py` and
`make check`. The sequences worker checks all 29,700 combinations of
eleven callers, fifteen buffers, twelve decoders and fifteen scanners.
Exactly 108 pass. A nonzero initial cursor can panic on empty input.
Type-check it and require semantic rejection without executing it.

The [driver](../../profiles/ingest/replay.rs) compares complete reports,
published reads, retry offsets, retry lengths, continuation peaks and
actual loan addresses at optimization levels 0 and 3. Cover 16,457
offers, including 1,949 partial publications and 1,174 with saved
continuations. The model predicts 22,987 attempted pushes. Reversing input, writing
zeros, suppressing descent, reversing the stop condition, freezing the
cursor and returning the prefix change 2,667, 4,767, 10,487, 13,958,
5,432 and 13,958 transcripts respectively. Compare each faulty transcript
with its own prediction. Check legal independent uses and require
specific compiler diagnostics for a second mutable borrow and for dropping
a still-borrowed input.

The I1 `sequence.ingest` sample binds the projected source and use sites,
tool context, proof closure, caller and component decisions, controls and
transcripts. Missing, changed or detached observations fail comparison.
The sample itself cannot supply verification evidence for another run.

Trust source interpretation, module resolution, standard library and
borrow checker behavior, successful allocation, the compiler, execution
environment and observation harness. Neither a runtime match nor the
projection establishes whole-language correspondence, machine execution
or production qualification. R0, admission and offline proof authority
are unchanged.
