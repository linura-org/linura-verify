# Offline S4 release-gate snapshot

## Status

Experimental S4 composition diagnostic. It does not authorize release,
deployment or qualification.

## Decision

Compose a consumer-pinned snapshot containing the exact revision and source
inventory, the seven release gates, every coverage scope, platform withdrawal
records and an before/after comparison for an unrelated profile. Every gate
must remain `pending`; coverage remains `INCONCLUSIVE`; withdrawn simulation
cases cannot be represented as observed platform results. The report is
`diagnostic_only`, `ready=false` and `INCONCLUSIVE` even when no gaps are
found.

The CLI hashes a regular repository source file independently of the snapshot
and refuses stale or malformed records. It does not execute a measurement
service or trust a record to appoint a checker. A changed unrelated profile is
reported rather than pooled with the requested scope.

## Controls and limits

Tests reject a missing or passed gate, an observed-but-withdrawn platform
case, changed unrelated decision, malformed input and a bad source record.
The real checked-in F6 file is used as the CLI source input. This protocol
does not authenticate a platform observation, prove a physical target, verify
the underlying replay, or replace the existing release coverage, trust,
reproduction and independent review procedures. Qualification remains open.
