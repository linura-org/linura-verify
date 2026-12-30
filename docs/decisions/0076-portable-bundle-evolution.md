# 0076 · Portable bundle evolution

## Decision

Portable evidence remains a versioned, canonical envelope. Revision 1 is
decoded only when every top-level field is known and every extension is
declared. Unknown critical extensions are invalid; non-critical extensions may
survive transport but cannot alter the meaning of the body.

The migration experiment converts a valid revision-1 envelope to revision 2
without changing the body identity. The migration record is itself fixed and
requires replay. A revision change, body change or future semantic extension
must invalidate old replay evidence. Migration never upgrades a decision,
proof or deployment status.

## Reproduce

tools/portable_bundle.py bounds the envelope, rejects duplicate keys,
non-canonical bytes, unknown critical extensions, stale migration records and
unsupported revisions. tests/test_portable_bundle.py covers round trips,
truncation, extension ordering, stale migration and body identity.

The implementation is a transport control, not a schema for arbitrary
evidence bodies. It does not fetch files, interpret claims, or provide
qualification. A consumer must independently decode the migrated body and
replay it under the current policy before using it.
