# 0139 · Check allocation generations through Rust buffer growth

## Decision

[B5](../../ROADMAP.md#identifier-inventory) needs to distinguish two live
shared handles to the same allocation. The [counting audit](0117-allocation-provenance-aliasing.md)
accepts two releases after two shared borrows. Releasing the first handle
twice projects to exactly those counts. The final allocation, return values
and even the complete allocator transcript can agree.

Add a bounded refinement to the [existing audit](../../tools/allocation_provenance.py).
Each nonempty prefix of up to 4,096 events belongs to one owner. A triple
carries an operation, its input generation and an argument. Allocation starts
at generation zero and produces generation one. Allocation and growth take
a positive unsigned 64-bit size. Successful growth advances the generation
even when the physical address does not change. Drop takes zero and is final.
Neither owner operation may consume live aliases.

Shared and exclusive borrows issue consecutive positive serials across all
generations. Each shared finish consumes its named handle. A write requires
the live exclusive serial and a close consumes it. Replay erases serials only
after these checks and still requires the original allocation audit. The
[Lean interpreter](../../lean/AllocationHandles.lean) checks transitions
independently. For arbitrary successful suffixes, the proofs show that
released handles stay retired, two shared finishes use different serials and
pre-growth generations cannot be used again. Writes require the current
exclusive alias and no shared readers. The axiom audit allows only propositional
extensionality. The trace-length bound belongs to the Python input boundary.

## Correspondence and controls

The [projection](../../tools/allocation_client.py) consumes the entire
[safe Rust client](../../profiles/generation/client.rs) with a closed token
grammar. It resolves which of two shared views each final read consumes,
the selected byte write and the additional reservation. The
[caller](../../profiles/generation/trial.rs) fixes creation, edits on both
sides of growth, observation windows and final destruction. Its bytes and
the existing [D5 meter](0060-buffer-allocation.md) are pinned. The checker
binds the interpreted clients, actual staged inputs, expected observations,
trace packet, flags, tool pins and target to the measurement.

A finish is a logical obligation to inspect a particular view exactly once.
Rust permits copying a shared reference. Calling finish twice on one copy is
safe Rust and violates this protocol. The checker distinguishes that edit
from reversing the two finishes. A complemented write changes functional
observations. Reserving one extra byte changes capacity and callbacks while
preserving initialized data. Every variant is compiled and executed at
optimization levels zero and three with overflow checking. The final decision
compares the observed bytes and resource windows with the reference and
requires a valid protocol. Each mutant also has its own exact expected
transcript so an unrelated failure cannot satisfy a control.

Use `make check` with the pinned tools. Group 7 retains the existing allocation
trials and adds `allocation.handles`. Each of five clients runs 2,560 cases
per build over every byte at distinct first, middle and last positions.
Lengths 1, 8, 19 and 64 grow to capacities 2, 16, 32 and 128.
The caller measures zeroed creation, both edits, growth and drop, recording
all initialized bytes after each edit and immediately after growth.
Lean and Python compare 368 distinct prefixes including generation drift,
conflicting borrows, invalid sizes and repeated releases. Run
`python3 -IB -m unittest discover -s tests -p test_allocation_client.py`
for the [projection and transcript regressions](../../tests/test_allocation_client.py).

## Limits

This advances an L2 identity obligation at the L3 boundary with finite L6
observations. Trust remains in the source interpretation, caller, library,
compiler, allocator instrumentation and observation protocol. The proof
covers abstract transitions. It does not derive Rust borrow checking,
pointer provenance, physical relocation, allocation failure or panic behavior.
The callback expectations apply only to these builds and inputs. There is no
new unsafe code, general memory bound, independent source attestation, R0
support, gate completion or release qualification. The existing unwind
observations keep their original scope.
