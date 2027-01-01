# 0147 · Mutable lease source correspondence

> **Current cross-reference.** A10's model and Rust replay are defined by
> [ADR 0084](0084-mutable-references.md). This record binds the exact
> profiles/mutable/views.rs operations consumed by that replay. It does not
> replace the A10 model proof or claim general Rust lifetime inference.

## Status

Experimental source-to-model correspondence for the A10 fixture. The mapper
treats Rust as inert bytes. The separate pinned replay compiles the reviewed
fixture and the controlled variants.

## Decision

[ADR 0131](0131-mutable-selection.md) already pins the complete source
and compares seven guards with ordered selection. The two selection bits
alone cannot distinguish a wrong read or write from a correct one, or
tell which of two successful, disjoint results was returned first. Keep
that existing selector and its source pin.

The consumer records a source map for the checked mutable lease implementation.
It requires one exact Lease<'a> mutable-slice representation, the read, write
and consuming release methods, checked extents for both requests, explicit
empty-range branches, both split_at_mut branches and the rejecting overlap
fallback. Each required source occurrence is unique and retained with its
line and column. The map also commits the complete source SHA-256 digest.

The A10 measurement input includes the source-map implementation and a
canonical source-map record in addition to the Rust fixture. A changed
operator, guard, split origin, duplicate occurrence, path or line ending
therefore invalidates the source identity before replay. The adversarial
mutations cover a strict-bound change, an inverted empty-range guard and a
wrong split origin. Each must invalidate the map. Reject alternative
spellings and decoys against the same complete reviewed source before
using the reported locations. The separate selector still exercises its
own equivalent spellings and negative controls.

## Effect controls

Use the existing [driver](../../profiles/mutable/corpus.rs) and the
[Lean replay](../../lean/MutableViewsTests.lean) for the unchanged 24,400
histories. Within that transcript select every pair of disjoint live
one-byte leases with probe index zero. Owners of lengths two through
four give 20 ordered pairs and two release orders give 40 histories.
The measured mutable controls phase exercises four additional Rust
variants together at optimization levels 0 and 3. All still issue both
leases. The checker compares the complete output bytes, including the
surviving lease and the final owner.

- A changed read flips the low bit of each of the seven observed bytes.
- A changed write flips the low bit of the stored value. The two write
  markers cannot coincide with initial bytes, status flags or the later
  owner update in these histories.
- Reversing the returned places in either split branch must match the
  checked transcript for reversed requests on exactly its 20 histories.
  The other 20 must retain their original bytes.

These are differential controls against the same finite model transcript.
They supply no new theorem about the Rust language or a general parser.

## Controls and limits

The mapper is a deterministic structural check, not a Rust parser or proof of
compiler semantics. It does not prove that split_at_mut has the intended
library behavior, that the model corresponds to all Rust programs, or that the
compiler preserves the source relation. It excludes mixed registries,
reborrowing, unsafe code, panics, unwinding, concurrency, native execution
and production qualification. Existing A10 model, Rust, Lean and compiler
controls remain required.

## Reproduction

Run the focused checks.

    python3 -I -B -m unittest discover -s tests -p 'test_mutable_source_map.py'

Then run the existing mutable fixture test and the repository's pinned
make design/make check phases. The focused test asserts all eleven source
obligations, stale records, source mutations and effect transcripts. Hosted validation remains required
for the full vertical replay and compiler controls.
