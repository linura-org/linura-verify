# 0130 · Compose a gather calculation from guarded byte leaves

## Decision

Use the existing [G2 mix function](../../profiles/gather/stencil.rs)
as a bounded F9 case. Its checked and wrapping calculations share two
operands but require distinct results. The first failing addition must
remain visible even when the low byte is unchanged.

Project the first function from the bounded fixture after its fixed
crate attribute and import. Only blank lines and plain ASCII line
comments may intervene. Reject a matching declaration hidden in a
comment, string or disabled item. This projection covers the reviewed
function only and does not resolve calls in arbitrary Rust programs.

The [composition](../../lean/F9.lean) fixes the exact function spelling
and interprets its operations through a private caller model. Supply
separate frames for the two wrapping calls and up to two checked calls.
The first checked overflow skips the final checked call. Every executed
leaf must preserve the [private convention](0116-f6-calling-convention.md).
A missing frame produces no observation. It cannot supply an arithmetic
fault code.

## Proof and replay

The [restricted consumer](../../lean/F9Replay.lean) constructs its goal
from the actual Rust function bytes, both F5 parents and both F6 images.
It constructs the proof separately from the reviewed lowering. Require
the F6 certification, [guarded call](0095-relocated-leaf-use.md) and
preserved state for every ready operand pair. Establish a concrete family
of ready frames for every leaf up to 32 bytes. This witnesses that the
symbolic premises are satisfiable. It supplies no host observations.

The checked composition yields the [G2 ideal result](../../lean/GatherNumerics.lean)
for all byte pairs. The axiom audit allows only propositional
extensionality. Require rejection without partial results on a changed
failure tag, a substituted parent and a same-reply saved-register clobber.
Restore the original files and require fresh replay.

## Validation

Run `python3 -I -B tests/test_f9.py` for the
[controls](../../tests/test_f9.py) and `make check` for isolated replay
and both full component campaigns. The [driver](../../tools/f9.py)
binds both G2 observations and all three F6 phases to the exact source,
toolchain inputs and images. Compare the interpreted calls with the
G2 oracle over 65,536 ordered pairs. Require 16,512 successful checked
sums, 32,768 first-stage overflows and 16,256 second-stage overflows.
G2 retains the Rust comparisons at optimization levels 0 and 3.

Separately reconstruct the relocated leaves for the boundary pairs
(127, 1), (127, 2) and (128, 1). Require the exact call order and test
expiry, [revocation and changed source](0122-load-use-revalidation.md)
at each reached call. Recheck the two preserved-register failures
independently of the arithmetic replies.

## Limits

This experiment assumes the source projection, Rust library semantics,
compiler behavior, correct setup of each private call frame and accurate
environment observations. It interprets bytes as data. It establishes no
machine-code correspondence for a Rust compiler, native caller sequence,
operating-system loader, platform ABI or physical device. No execution,
admission or release authority changes.
