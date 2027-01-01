# 0138 · Project atomic order sites into the one-slot model

## Decision

The [C5 model](0079-queue-publication.md) has four ordering switches.
The [actual driver](../../profiles/publication/handoff.rs) shares one poll
between the producer and consumer. Its three source sites generate eight
distinct order combinations. Keep the existing exact driver digest for
native execution. For projections only, accept relaxed substitutions at
those three sites if restoring their strong orders produces exactly the
reviewed digest. This preserves the wait predicate, payload accesses,
worker roles, handoff order, and all other bytes. The diagnostic reports
spans only for the unchanged driver.

## Exercised boundary

Run `make check`. Both C5 phases bind the projected variants, mapping,
verifier and proof. Rust checks the seven weakened sources without executing
them. The original implementation still runs all 258 handoffs at both
optimization levels. Its observed version stream uses the extracted order.
The original 16 abstract order combinations and 2,423 classifications
remain mandatory.

Lean proves that the two handoffs are necessary and sufficient for every
coherent payload read to return its current version across all round counts.
A missing publication permits an initial read. Missing reuse permits an
overwrite. Python and Lean check two occurrence witnesses per source
combination. Equal bytes can conceal an incorrect version from ordinary
FIFO replay. Run `python3 -I -B tools/publication_source_map.py .` to inspect
the real source.

## Limits

The proof concerns the projection under the assumptions of ADR 0079.
The byte-to-operation adapter and Rust toolchain remain trusted. Weak
orders are model controls only. This experiment establishes neither
a full Rust or hardware memory model nor admission or release qualification.
