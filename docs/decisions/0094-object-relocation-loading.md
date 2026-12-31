# Object relocation and loading relation

## Status

Experimental P2 design record. This check is diagnostic and does not load or
execute native code.

## Decision

Carry the existing F6 inert-byte relation through a deterministic object
manifest, relocation pass and load check. Each object is bound to its exact
bytes, relation digest, exported symbols, relocation target digests and
startup-dependency digest. Linking uses a fixed object order, 16-byte section
alignment and a consumer-selected page-aligned address. Only declared symbols
may be relocated, and field overflow is rejected. Loading rebuilds the link
from the retained manifests and compares every image byte and root.

The consumer must retain the expected object and relation roots outside the
candidate record. A changed relocation target, startup dependency, object
byte, entry, load address or linked image is rejected. Missing evidence is a
failure, not an empty successful link.

## Controls and limits

The implementation never invokes a linker, loader, compiler or instruction.
It reads only a regular non-symlink file for its CLI diagnostic. Tests cover a
changed relocation target, startup drift, stale object roots, an invalid load
address, a tampered image and a real checked-in Lean input. The model does not
establish native ABI, relocation semantics of a platform linker, loader
permissions, startup behavior, hardware correspondence or production
qualification. Those remain open under P2.

## Trust and follow-up

The Python parser, digest implementation, manifest constructors and link/load
model are trusted for this diagnostic. The F6 relation remains inert data and
must be checked independently. A future native comparison must bind object
format, relocation semantics, linker inputs, loader policy and host evidence
without reusing this diagnostic as authorization.
