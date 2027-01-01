# 0055 · Check sequences of nested length-prefixed fields

> **Current cross-reference.** A14 covers the nested report and its ordering. [D6](0081-sequence-frames.md) counts the live continuations for the same traversal.

The [single-field parser](0030-length-field.md) returns one payload and the untouched suffix. Many records consist of a sequence of fields, each of which can contain another sequence. A nested reader must stop at its parent's payload boundary even when a sibling provides enough bytes to finish a malformed field.

## Grammar and observations

The caller selects a nesting depth. At depth zero, payloads are opaque. At positive depth every payload must be a complete sequence at depth one less. Siblings retain the original depth. The empty sequence succeeds at every depth. An empty field consumes two header bytes.

Read left to right, descending into a child before visiting the next sibling. Record each successfully parsed field's absolute header offset, size and remaining depth in that order. On success the cursor is the length of the entire input. On failure it is the absolute start of the first invalid field. The failure records its remaining depth and distinguishes short header, total length overflow and short payload in that order. The preceding fields, including successfully framed ancestors, are diagnostic history. A failure never establishes validity of the message.

For example, at depth one `02 00 01 00 00 00` starts with a two-byte payload. Its child declares one payload byte and has none. Report short payload at offset 2. The two bytes at offsets 4 and 5 belong to another field. The same bytes at depth zero parse as two complete fields.

## Proof and bounds

The [Lean model](../../lean/FieldSequence.lean) works over all finite initialized byte slices and natural nesting depths. It uses `LengthField.parse` and the existing immutable span operations. The independent `Parsed` relation uses the mathematical `LengthField.Contract` for every field. Its nested success rule requires exact child consumption before continuing. Its error rule propagates the child's fault without visiting the sibling.

- `progress` accounts for the two header bytes, the payload and the entire suffix. Both recursive views have strictly fewer bytes. `total` proves that the original input size as recursion fuel suffices to satisfy the grammar and work bound.
- `position` proves the exact end on success and a cursor inside the current view on failure. Cumulative offsets use mathematical indices. The 65,535 limit applies separately to the consumed size of each field.
- `subview` preserves the mapping of every readable byte to its original position. `original` shows that each recorded header exists at the reported offset in the original input, decodes to the reported size and bounds the entire payload.

Count one end check per sequence invocation, including empty input, plus the single-field parser's trace length when nonempty. Each local charge is at most eight. For a field with payload length `a` and suffix length `b`, the subcalls together cost at most `8a + 1 + 8b + 1`. The two header bytes pay for the local charge and the extra end check. The total is at most `8 × input length + 1`. This measure excludes report construction, copying, runtime stack and allocation costs.

## Offline comparison

Use `make check`. The [driver](../../tools/field_sequence.py) computes reference transcripts using absolute positions and explicit containing limits. The [Lean tests](../../lean/FieldSequenceTests.lean) audit the proofs under the existing `propext` allowance. The [Rust parser](../../profiles/parser/sequence.rs) reuses the reviewed single-field implementation. Its [test harness](../../profiles/parser/repeated.rs) checks that every payload is a view into the original input. The reviewed Rust depth parameter is a byte.

The phases `sequence.model`, `sequence.rust` and `sequence.controls` share identities for the inputs, corpus and expected observations. The 16,153 trials include every string up to five bytes over five boundary byte values at depths zero through three, all one-byte payload values, empty fields, deep nesting, multiple faults, maximal fields and offsets beyond 65,535. Both Rust optimization levels must match the entire reference transcript. Resetting error offsets to zero changes 2,062 trials. Discarding child failures changes 1,180. Each faulty implementation must reproduce its own predicted transcript.

The [sequence correspondence phase](0112-nested-sequence-effects.md) checks the projected control effects of the Rust caller under the single-field decoder premise. The universal proof concerns the Lean parser and accepted effect programs. The Python oracle, test transport, Rust implementation, toolchain and host remain separate assumptions for the differential comparison. No general Rust mapping, physical resource limit or release authorization follows.
