# 0148 · Shared-view source correspondence

> **Current cross-reference.** A9's model and Rust replay are defined by
> [ADR 0044](0044-shared-views.md). This record binds the exact
> profiles/borrow/views.rs operations consumed by that replay. A10's mutable
> lease source map is separate.

## Status

Experimental source-to-model correspondence for the A9 shared-view fixture.
The checker treats Rust as inert bytes and never compiles or executes it.

## Decision

The consumer records a source map for the shared loan implementation. It
requires the exact borrowed-slice representation, acquisition signature,
checked extent, bounded slice selection, scoped subloan, read and consuming
release methods, and checked mutable update assignment. Each obligation is
unique, ordered, and retained with line and column. The complete source
SHA-256 digest is part of the map.

The shared-view measurement input includes the mapper implementation and a
canonical map record alongside the Rust and Lean inputs. A changed checked
operator, slice expression, method ordering, update guard, source path or
line ending therefore invalidates the replay subject. Three adversarial edits
cover unchecked addition, a substituted slice result and a changed update
assignment; all must fail closed.

## Controls and limits

This deterministic structural mapper is not a Rust parser and does not prove
compiler or standard-library semantics. It does not establish general
lifetime inference, mixed mutable registries, reborrowing, panic or unwind
behavior, concurrency, native execution or qualification. Existing A9 model,
Lean, Rust and compiler controls remain required.

## Reproduction

Run:

    python3 -I -B -m unittest discover -s tests -p 'test_shared_view_source_map.py'

Then run the existing shared-view test and pinned repository design/check
phases. The focused test asserts ten source obligations and three mutation
failures. Hosted validation remains required for the full vertical replay.
