# 0043 · Compare the outputs of two R0 replays

> **Current cross-reference.** For [S4.2](0028-release-coverage.md), Q01 compares decisions across clean hosts. [X6](../../ROADMAP.md#identifier-inventory) studies independent experimental reproduction.

[Q01](../qualification.md) requires two independently prepared clean hosts. This diagnostic handles the comparison after collection. The reviewer keeps the expected canonical plan and original packet digests outside both reports. Matching a second copy of the wrong report cannot resolve a plan discrepancy.

## Collect and compare

1. Freeze the revision, R0 configuration, compiler, policy and the reviewed plan and packet. Record their identities independently. Use the same packet on both hosts. Each host must prepare its own clean checkout and replay without the original worker. Keep the two preparation records, logs, command exit statuses and raw reports separate.
2. On each host run the [offline interface](0008-offline-interface.md) with the reviewed plan. Retain the canonical JSON output only after successful replay.

```sh
python3 -I -B tools/verify.py replay --packet packet.json --expect-plan plan.json --json > replay.json
```

3. Transfer the two reports to a reviewed checkout as separate files. Keep each nonempty preparation receipt with its own report, in the same order. Use the independently retained lower-case SHA-256 digests of the canonical plan snapshot and exact packet bytes.

```sh
python3 -I -B tools/reproduction.py host-a.json host-b.json packet.json \
  --expect-plan "$PLAN_PIN" --expect-packet "$PACKET_PIN" \
  --host-receipt host-a.receipt --host-receipt host-b.receipt
```

Exit 5 returns a diagnostic with qualification still inconclusive. Exit 2 means an invalid input or incomplete comparison. Discard output on interruption. Inspect every gap and keep the original reports for [explanation and comparison](0008-offline-interface.md). Inputs use the offline interface limits. Each pin must occur exactly once.

## What agreement covers

The [reader](../../tools/reproduction.py) validates both complete replay snapshots and checks each candidate's payload and audit against the same pinned packet. For each entry it compares the request, graph, statement set, audit, bundle and decision by canonical digest. A changed policy, trust report or axiom inventory matters even if the disposition agrees. The complete report digest also catches differences outside those components. The diagnostic applies to successful experimental R0 reports for one packet. It makes no equivalence claim across different proof encodings.

[Tests](../../tests/test_reproduction.py) rebuild a consistent second report under a different checker, remove an entry, and change the reference packet. The offline build also compares fresh direct and stored CLI replay and challenges both with a wrong plan. That exercise uses one host and leaves Q01 open.

## Later receipt binding

The original snapshot comparison is still used for the S4.2 single-host before and after check. It makes no claim about origins. The reproduction command now requires two receipt files. Each file is bounded by the packet limit. The `origins` field pairs each receipt digest with its report digest. Reordering the inputs changes the pairing. The cold regression uses two single-host preparation records for the direct plan and the stored manifest. It cannot provide two-host evidence.

The tool neither runs a proof nor authenticates the contents of a receipt. The caller must retain two distinct preparation receipts and the comparison binds their exact bytes as separate origin identities. This prevents a caller from silently reusing one receipt for both sides, but it does not prove that the receipt describes a host, timestamp or replay. Identical reports can still be fabricated. Validate the provenance, policy and independence separately. An empty gap list supplies no qualification or admission authority.
