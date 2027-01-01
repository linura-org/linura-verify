# 0144 · Bind independent target campaigns to host and toolchain identities

## Decision

[G4](../../ROADMAP.md#identifier-inventory) joins the
[platform observation](0118-platform-observation-identity.md) and
[complete F6 stream](0100-independent-target-evidence.md) under a single
consumer pin per capture. Otherwise two sites can present the same host's
bytes with different names, or a simulator record can be relabeled during
comparison. This check detects contradictory evidence. It cannot authenticate
identity, prove independent capture or qualify hardware.

## Capture and compare

Retain the original F6 scope, canonical encoding, run, target, runtime and
result digest from ADR 0100. Each stream has 589,824 bytes covering 196,608
calls. For a campaign use `linura-verify.f6-campaign/v1` for `format` and add
the following fields to each record.

- `host` and `source` identify the collecting host and evidence source.
- `toolchain` is the SHA-256 digest of the independently retained toolchain
  manifest, distinct from a Git revision. All digests and pseudonymous
  identities are 64 lowercase hex characters and cannot be all zero.
- `kind`, `platform`, `kernel` and `configuration` use the ADR 0118 contract.
  Check the same simulator words in `runtime` for physical claims.

Compute each record pin over the exact canonical JSON with its final newline.
Supply the two classifications and collection sites independently. For example,
use these classifications for simulation and unconfirmed collection.

```sh
python3 -IB tools/target_evidence.py campaign "$revision" \
  first.json "$FIRST_PIN" simulation "$FIRST_SITE" first.bin \
  repeat.json "$REPEAT_PIN" unverified "$REPEAT_SITE" repeat.bin
```

The [reader](../../tools/target_evidence.py) requires separate files, including
distinct stream inodes, and distinct run, target, site, host and source IDs.
Malformed input, missing repeats or reused identities stop with exit 2 and
no report. A complete comparison exits 5 and remains `INCONCLUSIVE`.
A match requires both recorded and consumer-supplied physical classifications,
matching platform, kernel, configuration, toolchain and runtime, current
scope and agreement of both full streams with the oracle and each other.
The report locates the first differing entry, operands and register per
comparison. Two identical wrong captures still fail independently.
The historical observation and `compare` command keep their original contract.

## Limits

Run `python3 -IB -m unittest discover -s tests -p test_target_evidence.py`.
The [offline tests](../../tests/test_target_evidence.py) exercise the real CLI
and an independent arithmetic fixture. Synthetic labels and matching outputs
provide no physical evidence. Copying a stream or inventing metadata can evade
identity checks. P2 still requires independently retained physical captures
and external provenance checks. Compiler provenance, portability, ABI
preservation, independent proof replay and all release gates remain separate.
