# 0119 · Compose the field decoder with the recursive scanner

## Decision

The [A14 scanner](0112-nested-sequence-effects.md) previously assumed
the field operation on each invocation. Supply the [A13 projected
decoder](0110-checked-slice-projection.md) on every descent and sibling
step. Keep both component checks and their original command entry points.
Their definitions and audits now live in [SliceKernel](../../lean/SliceKernel.lean)
and [SequenceKernel](../../lean/SequenceKernel.lean) so the two programs
can share definitions without competing entry points.

[LinkedScanner](../../lean/LinkedScanner.lean) maps each of the three error
tags to a distinct decoder outcome. For success it reconstructs a bounded
span and checks the consumed length, remaining origin and remaining length.
The round trip theorem recovers the original dependent result. The decoder
reads that result from the evaluated projection, with a proof that a
well-formed result exists on **every** input under the agreement check.

The scanner takes this implementation as a parameter. Induction covers
arbitrary fuel, depth, absolute base and input. At the public entry point
each accepted pair therefore returns the entire grammar report, with
original payload positions, exact consumption and first-error order.
The accounting trace comes from the model. It measures no implementation
cost. The transitive axiom audit allows only propositional extensionality.

## Validation and limits

Run `python3 -I -B tests/test_linked_scanner.py` for the input and identity
controls and `make check` for the offline proof and Rust experiments.
The [consumer](../../tools/linked_scanner.py) regenerates both components
and checks that they use the same field module. Lean checks the Cartesian
product of twelve decoder projections and fifteen caller projections.
Nine pairs must agree. Each of the other 171 must fail at least one check.
The measured phase binds both original projection identities, matrix,
drivers, proof and paired executions. Missing or stale components invalidate
the measurement.

Three paired Rust builds at each optimization level exercise a valid
alternative spelling, a decoder that reverses byte order and a scanner
that loses the inner error position. The witnesses include a trailing
sibling and a truncated inner header. The latter must fail at offset four.
The existing component corpora and mutations still run independently.

This experiment addresses L2 and L4. It connects the projected semantics
only. Extraction, slice operations and the pinned Rust compiler remain
assumptions. Rust uses byte depth and requires sufficient stack and
allocation resources. No general Rust source theorem, native code
guarantee, admission decision or qualification result follows.
