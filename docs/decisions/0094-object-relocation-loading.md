# Object relocation and loading relation

> **Current cross-reference.** ADR 0094 records the [F7](../../ROADMAP.md#identifier-inventory) relocation and loading relation. P2 refers to the [roadmap priority for qualifying a selected platform](../../ROADMAP.md#p2--qualify-the-selected-platform).

## Status

Experimental P2 design record. This check is diagnostic and does not load or
execute native code.

## Decision

Carry the existing F6 inert-byte relation through a deterministic object
manifest, relocation pass and load check. Each object is bound to its exact
bytes, relation digest, exported symbols, relocation target digests and
startup-dependency digest. Linking uses a fixed object order, 16-byte section
alignment and a consumer-selected page-aligned address. Multiple fields can
reference the same exported symbol. Each field has its own offset, width and
addend. Duplicate or overlapping byte ranges within an object and field
overflow are rejected. Loading rebuilds the link from the retained manifests
and compares every image byte and root.

Before linking, the consumer retains the ordered object roots and relation
roots **and** computes `manifest_root` from its own reviewed inputs. All three
pins must come from outside the candidate record. The manifest pin is the
SHA-256 digest of compact UTF-8 JSON with sorted keys and preserved array
order. It covers each object name, byte root, relation, ordered exports,
startup dependencies and ordered relocations (offset, width, symbol, target
root, target digest and addend), plus the requested entry, startup sequence
and load address. Changing metadata can leave the image bytes unchanged.

Loading checks both the declared and rebuilt identities against these pins.
The entry must be an actual export. The complete supplied symbol table must
match the rebuilt integer addresses exactly. Recomputing a candidate image
and its digest cannot substitute for the independent pins.

## Controls and limits

The implementation never invokes a linker, loader, compiler or instruction.
The CLI uses a bounded nonblocking read of one regular non-symlink file
(1 MiB maximum). It derives its demonstration inputs locally. Tests include
recomputed images with stale object or relation claims, reordered metadata,
forged symbols, missing exports, input growth and a checked-in Lean file.
The model does not establish native ABI, relocation semantics of a platform linker, loader
permissions, startup behavior, hardware correspondence or production
qualification. Those remain open under P2.

## Trust and follow-up

The Python parser, digest implementation, manifest constructors and link/load
model are trusted for this diagnostic. The F6 relation remains inert data and
must be checked independently. A future native comparison must bind object
format, relocation semantics, linker inputs, loader policy and host evidence
without reusing this diagnostic as authorization.
