# 0040 · Decode configuration and implementation dependencies in Lean

## Decision

[J9](0011-admission-model.md#j9-object-dependencies) checks a proposed closure against a consumer decoder. A decoder that reports an empty list for every object can let the direct inventory pass. Even a complete set of objects can hide an omission. Suppose both implementations import the same file. Removing the edge from just one implementation preserves the reachable set.

[J13](../../lean/ObjectDecoder.lean) fixes the decoder for three roles in one development profile. It derives the ordered reference list directly from each object's bytes. A repeated use must appear at each position even when [J10](0011-admission-model.md#j10-bounded-object-reads) needs only one binding and one read. A malformed object of a recognized role withholds the result. Only unrelated roles use the separate consumer decoder.

## Input scope

The profile uses canonical ASCII JSON, sorted fields, no whitespace between tokens and one final line feed. Each container fits in 16,384 bytes and has 1–32 entries. A key is at most 128 bytes. Each reference has the complete [v1 encoding](../evidence-format.md#bytes-and-limits).

| Role | Meaning and dependencies |
| --- | --- |
| `configuration` | Development index with exactly `format` equal to `linura-verify.inputs/v1` and `mappings` from names to mapping references. Names match `[a-z][a-z0-9_]*`. Each mapping declares at most 16,384 bytes. |
| `mapping` | Source-only [I5 capture](../../tools/i5.py) with format `linura-verify.implementation/v1`, profile `A5/v1`, null image, consumer-selected model identity and a `sources` object containing `lib.rs`. Each path consists of slash-separated names under the index grammar with a final `.rs` suffix. Source references declare at most 65,536 bytes each and 262,144 bytes in total across uses. |
| `source` | A nonempty byte string within the v1 object limit. It has no further object imports in this profile. Dependencies between Rust modules remain a separate extractor concern. |

No label selects a host path. There is no recursive index or image support. The mapping reference frames the exact descriptor bytes as a v1 object. I5's own subject digest continues to identify the descriptor in its original store. The bare model identity selects an interpretation and contributes no object edge. The profile does not reinterpret existing M0 or R0 configurations or introduce a public wire format.

## Proof and remaining trust

The scanner searches at most 32 fields and bounds the label and decimal slices. [J4](../../lean/Reference.lean) checks each candidate reference. The decoder compares the entire container with its canonical reconstruction, including delimiters and termination. A successful prefix is insufficient.

| Result | Scope |
| --- | --- |
| `spanWidthExact` | For every permitted fixed-role reference, its encoded width is recovered with arbitrary suffix bytes. |
| `decodeAsExact`, `readExact` | The scanner returns a list exactly when the bytes have the specified encoding and ordered references, with explicit dispatch for leaves and other roles. |
| `exactImports`, `omission` | In a closed inventory the proposed list equals the list defined by those bytes. Any difference, including an omitted shared use, rules out closure. |
| `pathExact`, `snapshotExact`, `checkedSnapshot` | For a successful bounded check, paths from the required roots defined by the encodings reach exactly the references with matching reader-supplied bytes in that snapshot. Every entry has the specified imports. |

The change replaces the finite import answers for those three roles in the development model. The consumer still chooses the profile, model, context and roots. The proof assumes the digest function, stable reader, other decoders and valid findings. It covers the specified encodings and object paths. Relating source files to a theorem, establishing that an inventory describes a whole program and validating public replay remain separate work. The public replay rules, evidence contract and release criteria are unchanged. Registering the build inputs changes the pinned checker identity. Follow the [migration procedure](0010-local-trust.md#migration-and-evaluation) for policy-bound use.

## Reproduce

Run `make design` for the [offline tests](../../tests/test_object_decoder.py). With pinned tools run `make check` for the axiom audit and [differential checks](../../tools/decoder_checks.py). The `j13.decoder` measurement covers the capture and standalone decoder comparison. The enclosing admission run also checks the snapshot outcomes.

1. Capture two versions of the [relay crate](../../profiles/relay/lib.rs) with I5. Cross-check both inventories against A5 extraction. Index both mappings and alias one of them. Compare Lean's ordered imports with a separate [Python JSON decoder](../../tools/object_decoder.py). Vary the model, roles, keys, sizes, separators, ordering, duplicates, termination and individual reference fields.
2. Relink a simulated M0 case to the index. Compare the original table-driven direct case with the concrete decoder on the same bytes. Withhold the entire expansion, omit a shared edge, reorder or duplicate imports, drop a repeated use, omit a binding, add an unreachable object, change a rank or select a different model. Only the complete closure and its reversed inventory pass the concrete checks.
3. Independently remove, truncate, extend and alter each index, mapping and source in the temporary store. Compare identity verification separately from the graph result. A sound read can still fail the dependency check.

All findings in these cases are simulated. No case authorizes admission or qualifies a release.
