# 0147 · Mutable lease source correspondence

> **Current cross-reference.** A10's model and Rust replay are defined by
> [ADR 0084](0084-mutable-references.md). This record binds the exact
> profiles/mutable/views.rs operations consumed by that replay. It does not
> replace the A10 model proof or claim general Rust lifetime inference.

## Status

Experimental source-to-model correspondence for the A10 fixture. The checker
treats the Rust file as inert bytes and does not compile or execute it.

## Decision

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
wrong split origin; each must invalidate the map.

## Controls and limits

The mapper is a deterministic structural check, not a Rust parser or proof of
compiler semantics. It does not prove that split_at_mut has the intended
library behavior, that the model corresponds to all Rust programs, or that the
compiler preserves the source relation. It excludes mixed registries,
reborrowing, unsafe code, panics, unwinding, concurrency, native execution
and production qualification. Existing A10 model, Rust, Lean and compiler
controls remain required.

## Reproduction

Run:

    python3 -I -B -m unittest discover -s tests -p 'test_mutable_source_map.py'

Then run the existing mutable fixture test and the repository's pinned
make design/make check phases. The focused test asserts all eleven source
obligations and three mutation failures. Hosted validation remains required
for the full vertical replay and compiler controls.
