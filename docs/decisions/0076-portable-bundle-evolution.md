# 0076 · Portable bundle evolution

## Decision

Test a one-step change to the transport of a [canonical v1 candidate bundle](../evidence-format.md). Keep the request, graph, replay decision, original bytes and trust inputs under consumer control. The experiment adds no public reader, admission path, policy revision or external object resolver.

The [codec](../../tools/portable_bundle.py) uses the existing canonical JSON encoder, byte scanner and number limits. The format is `linura-verify.portable-bundle/v1`. Its transport revision is independent of every inner evidence revision. A reader can restrict support to a subset of revisions 1 and 2. It cannot enable another revision.

| Field | Rule |
| --- | --- |
| `body` | Object. The S0 experiment uses `pack` to validate the exact v1 bundle bytes before wrapping them. Canonical re-encoding must reproduce every byte including field order, whitespace and the final LF. |
| `extensions` | At most 32 objects ordered by unique ASCII name. Each has exactly `name`, `critical` and `value`. Names match `x-[a-z][a-z0-9-]{0,61}`. |
| `migration` | Absent on revision 1. Required on revision 2 with exactly `{"from":1,"replay_required":true,"to":2}`. Booleans and integers are distinct. |

The full envelope including LF must fit in 1,048,576 bytes, twelve levels of containers and 128 printable ASCII bytes per key or string. Integers range from zero to 16,777,216. The generic transport accepts Boolean and null values, including in extension data. The inner v1 schema remains unchanged. Encoding counts nested occurrences before serialization, including shared subtrees. Decoding bounds the wire before JSON construction. A valid original may be too large to wrap or migrate. In that case retain the original and refuse the conversion.

### Replay triggers

The sole recognized critical extension is `x-replay-required`. It must have both `critical` and `value` set to the Boolean `true`. Reject unknown critical names and attempts to downgrade this marker. Preserve all noncritical extension data verbatim through the one supported conversion. Such data cannot select a checker, grant an assumption or change evidence semantics.

`replay_required` reports a transport trigger for any revision change, change to canonical body bytes, critical marker on either side or revision-2 migration record. Even two identical migrated envelopes still carry that requirement. A false result means only that transport introduced no additional trigger. It cannot establish freshness, validate a proof or waive the [consumer's replay obligations](../admission.md#5-compatibility-and-reproducibility).

### Compare with independent evidence

The low-level encoder and decoder only describe transport syntax. The candidate comparison first repeats migration from the retained original and requires exact equality, including annotations. It recovers the inner canonical bytes with their LF and compares them with the independently produced candidate bundle. It decodes all four records with [the v1 reader](../../tools/evidence.py) and checks their complete links, coverage and decision consistency. Evidence references continue to bind kind, revision, length and bytes. A raw body digest is diagnostic only.

The comparison returns no verdict. A self-consistent set of metadata can be forged. Only the original proof objects enter kernel replay, with the consumer's independently constructed plan. The consumer never takes a decision, policy, trust snapshot or executable from the envelope.

## Reproduce

Run `make design` for the [transport regressions](../../tests/test_portable_bundle.py). The published v1 vectors preserve the inconclusive result and missing source bridge. Controls reject a forged acceptance, incomplete coverage, modified migration, wrong packet, cross-entry swap, malformed wire, unrecognized revisions, Boolean substitutions and resource overflows.

Run `make check` for the [offline integration](../../tools/portable_checks.py). Before removing the original proof packet, the build wraps and migrates both direct R0 results' candidate bundles. The existing public stored replay then checks the proofs again. Compare every recovered candidate against that fresh output and the original consumer plan. After changing a shared input, both fresh graphs still use the same proof bytes. Both old candidate bundles must fail comparison. Measurements `s0.transport` and `s0.compare` must match the Q01 plan, packet, report and entry count.

This is single-host experimental evidence for S0.2. It does not qualify Q08, Q16 or a portable archive implementation. [Local policy migration](0010-local-trust.md#migration-and-evaluation) remains separate. Updating the build driver changes pinned checker identities, so retain historical records and follow the existing policy migration procedure before policy-bound use.
