# 0056 · Derive the image and source imports of an I5 stack mapping

## Boundary

A historical stack implementation refers to both a lowered image and a crate. An inventory containing only its source references misses the image. [J13](0040-object-decoder.md) deliberately rejects such mappings. The consumer must select [J14](../../lean/ImageImports.lean) for the stack profile. Neither profile tries the other on failure.

The complete [I5 descriptor](../../tools/i5.py) must be canonical, at most 16,384 bytes and match the consumer's model identity. Its profile is F3/v1. The first dependency is the mandatory revision-one artifact reference. Its declared size is between one and 1,048,576 bytes inclusive. All remaining dependencies follow in source label order under the J13 file, path, count and aggregate byte constraints. Two labels naming identical bytes produce two uses. No label selects a host path.

## Proof

The shared [reference](../../lean/Reference.lean) lemmas recover the encoded width and fields given the kind, digit bound, digest length and fixed revision. Extracting a candidate cannot establish any of these conditions. The checker validates the artifact role and bounds, checks all source fields and demands byte-for-byte reconstruction including punctuation and the final line feed.

- `imageExact` characterizes all accepted mappings independently of the scanner. Its reverse implication rules out a decoder that rejects everything.
- `resolvedImage` connects the first import to a matching length and framed digest in any snapshot satisfying the generic [J8](../../lean/ObjectResolution.lean) resolution predicate. The digest function and acquisition of that snapshot remain assumptions.
- The artifact role belongs to I5. The public v1 reference table and J9 admission exclude it. This experiment neither extends their schemas nor derives a public admission decision.

## Replay

Run `make check`. The [Python comparison](../../tools/image_imports.py) captures an echo implementation through I5, recomputes both references from the captured objects and compares the Lean result with independent JSON decoding. The 25 cases include both length endpoints, repeated source uses, a null image, role confusion, duplicate keys and a mismatched model. The suite also replays the original J13 controls and checks that v1 continues to reject artifact references.

A changed image reference describes a different dependency. Even a correctly pinned image can implement the wrong program. Require the separate [I5 replay](0023-historical-implementations.md) for program correspondence. This comparison alone does not check the image instructions, Rust semantics, publisher or storage durability.
