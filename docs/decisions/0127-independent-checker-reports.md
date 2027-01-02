# 0127 · Compare independent checker reports over one exact scope

> **Scope.** This decision advances J19. It compares retained checker reports
> and does not authorize admission or qualify a profile.

## Decision

Each checker report binds a checker identity, kernel identity, statement,
inputs, proof object, disposition and ordered unique reasons. All identities
are non-zero SHA-256 digests. The disposition is one of the repository's five
explicit statuses. A comparison requires distinct checker identities and then
compares kernel, statement, input, proof, status and reason fields. Every
changed field remains an explicit gap with both values. Retain both
snapshots. The legacy scope field describes only the first observation.

These in-memory reports use the [five dispositions](../admission.md) and
a tuple of 1–32 distinct reasons, each 1–128 printable characters with no
surrounding whitespace. Preserve reason order. Two distinct reported checker
IDs set `independent` only in this narrow sense. `independence_verified`
stays false even for matching reports. A common kernel remains a shared
assumption. Distinct kernels are a gap in this same-kernel comparison.

Two stale reports may agree with each other. Use `compare_pinned` for a
specific request. Supply the ordered checker IDs, the exact checker source
bytes retained by the consumer, one expected kernel ID and the exact
statement, inputs and proof bytes from the consumer. Each
byte sequence must be nonempty and within the existing evidence object
limit. These are raw SHA-256 digests, distinct from framed v1 evidence
references. Keep every pin mismatch separate from differences between the
reports. Either kind of discrepancy prevents a match.

The complete report is required; matching status or matching proof bytes alone
cannot establish independent checking. Unknown or abbreviated statuses,
missing proof identity and duplicate reasons fail closed.

## Evidence boundary

`tools/checker_independence.py` validates report structure and compares
reported identities. It does not execute a checker, authenticate a kernel, inspect a
proof object, or establish that a statement is true. The ordered
`source_pins` retain the digests of the two supplied sources. This checks
byte identity only. It cannot establish authorship, execution or checker
independence. The result is diagnostic
and always `INCONCLUSIVE`; it cannot qualify J1/J19, S4 or V7. A future
consumer must retain the exact statement, inputs and proof bytes and replay
both checkers independently.

The tests cover matching independent reports, all scope/result drift,
same-checker reuse and malformed reason/status/proof controls. They use
[the J15 domain and certificate](0075-trust-refinement.md) with synthetic
reports and the actual Python disposition and Lean replay sources.
They cover malformed pins before comparison, changed source bytes,
common staleness and swapped identities. This does
not certify a second J15 implementation. Run
`python3 -I -B tests/test_checker_independence.py` and `make check`.
