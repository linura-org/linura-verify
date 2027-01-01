# 0144 · Bind independent target campaigns to host and toolchain identities

## Decision

The existing F6 observation comparison checks two retained streams against the
model, but its v1 record does not carry the host and toolchain identities in the
record itself. Extend the existing target-evidence checker with a v1 campaign
record that binds those identities, requires distinct run, target, collection
site and host identities, and requires one shared toolchain for a comparable
pair. Both streams must still match the complete F6 oracle and both records
must be classified as physical before the diagnostic can match.

The campaign reader consumes the same bounded stream and consumer pins as the
existing checker. It rejects v1 observations, missing provenance, altered
toolchains, reused hosts, nonphysical collections and any changed byte. The
new CLI action is diagnostic and returns `INCONCLUSIVE`; it cannot authenticate
a host, establish portability or authorize a release.

## Acceptance and limits

Focused tests use the repository's real F6 input inventory and the full
589,824-byte stream shape. They prove that a changed host, toolchain, physical
classification or record format changes the result. Hosted validation must
run the campaign against two independently retained physical captures; a
synthetic stream or matching pseudonymous IDs cannot establish hardware
evidence. The existing v1 reader remains for historical records.

This does not prove host identity, compiler provenance, device behavior,
portability, ABI preservation or qualification. Independent target evidence,
the release gates and the exact support matrix remain mandatory.
