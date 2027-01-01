# 0118 · Bound platform observation identity and comparison

> **Scope.** This decision advances G4. It validates observation records and
> comparison independence; it does not authenticate hardware or qualify a
> platform.

## Decision

Each observation binds a revision, platform description, kernel, toolchain,
configuration, source identity and result identity. Run, target and source
identities are required to be non-zero SHA-256 values. A revision is a full
40-character commit identity. The record classification is one of `physical`,
`simulation` or `unverified`; a simulation cannot be labeled as a physical
platform.

Two records are independent only when their run, target and source identities
differ. Matching results are compared only after both records validate, and a
changed scope or result is retained as a gap. A comparison without a physical
classification remains inconclusive. Equal records do not become independent
evidence merely because their bytes match.

## Evidence boundary

`tools/platform_identity.py` checks bounded record structure and comparison
rules. It does not authenticate host identity, inspect hardware, execute a
binary, or verify a kernel or toolchain claim. The output is diagnostic and
cannot qualify G4, S4 or V7. A future collector must bind these records to
independently retained bytes and a trusted collection channel.

Malformed records, reused identities, invalid revisions and simulator claims
under a physical label fail closed. The tests are negative controls for the
reader and convey no physical evidence.
