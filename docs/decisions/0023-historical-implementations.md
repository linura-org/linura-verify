# 0023 · Authenticate historical implementations

[I4](0022-checked-comparisons.md) compares contract formulas. I5 lets a consumer check which exact [A5 sources](0020-scalar-signatures.md) and [F3 images](0021-scalar-lowering.md) accompanied each revision. A revision name, Git tag, archived report or producer-supplied hash alone cannot establish this association.

## Run the example

On a supported Linux host with the [pinned tools](../../CONTRIBUTING.md#local-checks), run the following commands in a trusted checkout. Choose a new directory under a stable private parent.

```sh
python3 -I -B examples/history.py history-demo
python3 -I -B tools/verify.py diff history-demo/before.json history-demo/after.json \
  --objects history-demo/objects \
  --expect-before abef933928f73f431fa075f3c3c8edd7b707d6af2749bfe3685963dd9bf97124 \
  --expect-after f6ecdf2f436724025ce639ecc2b793a067167167716037ce6ec7a1fcc210adeb \
  --check-implication --json
```

The [example](../../examples/history.py) replaces `x` with `x + 0i16`. The original stack image still gives the same answers, yet it must fail replay against the new instruction table. The new contract also expands the legal domain from −10…10 to −20…10. Expect four implementation audits, two stronger contracts and `history.conformance` set to `unproved`. Omitting `--check-implication` still authenticates both implementations. Omitting all three history options preserves ordinary I4 behavior.

The example pins belong to this reviewed definition set. If they change, inspect the definitions and fixtures before updating them. For real revisions obtain each SHA-256 pin from a separate consumer-controlled record of the reviewed canonical matrix bytes, including the final newline. Protect the ordered pair against rollback and substitution. An attacker who chooses both the bytes and their expected digest can manufacture a consistent history. This offline design needs no new key service. Publisher identity, signing time, Git ancestry and freshness require independent evidence.

## Current capture boundary

I5 now validates source names during capture and descriptor replay.
Earlier captures checked source syntax only during extraction. The
canonical path consists of slash-separated names matching
`[a-z][a-z0-9_]*` with a final `.rs` suffix. The existing private
record reader bounds each string at 1,024 ASCII bytes. The separate
[J13 import profile](0040-object-decoder.md) retains its narrower
128-byte label limit, also used for J14 source imports.

Capture takes a snapshot of the input map. It checks inventory, source
sizes, optional image and complete record size before creating the
store or publishing an object. I/O failure during publication may
still leave unreferenced immutable objects. Publication writes the
descriptor last. Replay rejects invalid source names before reading
any referenced payload. Source syntax alone cannot establish module
closure, visibility, item validity or the correctness of an image.

Keep the historical model and example pins unchanged. The capture
checks mirror the pinned A4 source grammar without modifying that
historical extraction definition. Earlier valid records remain readable.
An invalid descriptor never becomes valid by re-pinning it.

## Capture a revision

1. Select a complete closed A5 crate. Use `a4.read_crate` on a dedicated absolute directory or supply a map from canonical relative source names to exact bytes. Include external modules and disconnected functions. Keep the private object store outside the source tree.
2. Call `i5.capture(objects, files)` for a source subject or `i5.capture(objects, files, image=image_bytes)` for a stack subject. Store the returned digest in the I4 row's `subject`. Multiple entries may share an implementation. Use the qualified extracted name as `entry`. A target and configuration select one implementation profile across revisions. The reserved names `source` and `stack` require A5 and F3 respectively.
3. Set `evidence` to null or store the evidence bytes under their raw SHA-256 digest and set the field to that digest. I5 checks their identity only. Review the complete matrix, including semantics, assumptions, exclusions and target assignments. Retain its pin separately from the archive.
4. Call `verification.diff(before, after, objects=objects, expect_before=old_pin, expect_after=new_pin, check_implication=True)` or use the CLI above. Both revision labels must be distinct. The same code may appear in both revisions. Added and removed entries are authenticated on their own side and remain open for comparison.

## What the consumer checks

The [driver](../../tools/i5.py) reads each canonical matrix once and checks both pins before opening the private store. A subject names a canonical `linura-verify.implementation/v1` record by raw SHA-256. The record binds the profile, a digest of the interpretation, a map of source paths to framed source references and an optional framed artifact reference. The local [identity function](../../tools/replay.py) covers the scalar and contract definitions, extraction logic and Lean pin. A definition change requires separate review. Historical definitions are never loaded as code.

Object names are validated digests. Source names are validated against the canonical A4 path grammar before capture and only then index an in-memory map. The existing [object reader](../../tools/object_reader.py) checks length, kind, revision and digest against the [framed bytes](../evidence-format.md#content-references). Shared bytes can be read once. Replay remains separate for each revision, target, configuration and subject. The driver reconstructs the complete source graph, checks requested roots and ordered signatures, then uses the [shared source check](../../lean/A5Check.lean). F3 also requires the [target theorem](../../lean/A5Replay.lean) for the exact submitted image. No historical Rust, build script or proof producer executes.

I4 matrix and output limits still apply. Subject records are at most 16 KiB. Each source tree retains the A5 limits of 32 files, 64 KiB per file and 256 KiB total. Images and normalized tables are bounded at 1 MiB each. The combined payload budget is 64 MiB with at most 16 MiB per evidence object. Invalid pins, incomplete inventories, changed models, failed replay and exhausted budgets return no comparison. A successful command reports diagnostics only.

## Trust boundary

Trust the independent pin selection, current reviewed checker, source extraction, normalized representation, codec, Lean kernel, isolation, host and stable single-owner store. Protect the checkout and store from concurrent writers. The result describes captured bytes under these definitions. It does not establish that the historical Rust compiler accepted the crate, that native code ran, or that the implementation satisfies its declared contract. A stronger formula alone cannot transfer an implementation proof. For eligible scalar ranges, [I6](0029-implementation-conformance.md) adds an independent conformance proof or checked counterexample. No history operation installs policy, issues a receipt or grants admission.
