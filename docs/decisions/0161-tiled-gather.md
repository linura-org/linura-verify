# 0161 · Carry guarded gather calls through a tiled launch

## Decision

Extend the [scalar F9 composition](0130-guarded-gather.md) to the
adjacent `stencil` caller in the same [G2 fixture](../../profiles/gather/stencil.rs).
Replacing `index - local` with zero at a tile boundary changes later
groups while retaining the entire scalar function and every byte-pair
result. A complete launch also exposes the fit flag and unused capacity.

Keep the fixed crate prelude. Select the caller immediately after the
scalar function, allowing only blank lines and plain ASCII line comments
between them. The [isolated consumer](../../lean/F9Replay.lean) reads both
exact projections independently of the proof. It requires the approved
F5 parents and F6 images under the same kernel and axiom checks.

## Contract

The [caller proof](../../lean/GatherLaunch.lean) derives the peer index
from the input position and width. For every successful [G1 schedule](0054-workgroup.md)
this index equals the peer in the owning workgroup. Out-of-input peers
supply the launch pad. Each active lane has its own symbolic call frames
with the same private convention as the scalar result.

For ready frames every active row agrees with the [G2 result](0080-gather-numerics.md).
The launch has three bytes per active input, a success tag, an exact
all-lanes fit bit and a distinct triple for each spare slot. Width one
wraps to the same lane. An empty input fits. A missing active row prevents
the whole observation, including any earlier arithmetic failures. The
private frames describe the modeled replacement calls. The Rust fixture
itself only executes arithmetic.

## Checks and boundaries

Run `python3 -IB -m unittest discover -s tests -p test_f9.py` for focused
controls. Run `make check` for isolated replay, Rust and the full campaign.
Use the original scalar corpus and all 323 valid launches, including
4,912 active lanes. Reject dispatch for the 24 invalid trials. The
[driver](../../tools/f9.py) checks the private-convention interpreter
against the G2 bytes and binds the tiled digest, caller digest and launch
count alongside both G2 and all three F6 phase receipts. Revalidate actual
modeled relocation on a late call with expiry, revocation or changed
source after earlier arithmetic faults.

Require four Rust controls at optimization levels 0 and 3. Changing tile
rotation, padding, the fit update or the spare tag must preserve the whole
scalar prefix and change the launch suffix. Each changed caller must also
fail isolated proof replay. Preserve the independent scalar failure-tag,
parent and saved-register controls and replay the restored inputs.

This is a fixed source interpretation. Review the selectors, Rust slice
and vector operations, indexing, normal allocation and completion, host
compiler, G1 schedule validation and frame observations. The launch model
assumes a successful G1 schedule. The driver enforces this boundary
before any dispatch. There is no proof of compiler output, native launch
code, general Rust binding, platform ABI, hardware or GPU behavior.
Admission, qualification, the TCB policy and offline replay requirements
are unchanged.
