# 0165 · Bound packet decoder work by the nested scan

## Decision

The [D6 receiver](0159-bounded-receiver.md) enforces the continuation
budget before it consults the packet. Its previous [decoder](../../profiles/field_wire/packet.rs)
could then build an arbitrarily large descriptor list for a tiny current
source, only to reject the list in the final comparison. An empty source
requires zero slots. A 960,006-byte packet can still supply 120,000
eight-byte field records followed by a well-formed six-byte terminal.
No field can belong to that parse.

In the [bounded caller](../../profiles/field_wire/limited.rs), use checked
multiplication and addition on the number of fields reached by the source
traversal. An overflow or any length other than eight bytes per field and
six for the terminal returns a mismatch before entering the decoder.
Retain the first blocked descent even when the packet length is impossible.
On a matching length retain every framing, field, terminal and current
view check. Length alone establishes no semantic or historical identity.
The [standalone reader](0142-field-wire.md) deliberately consumes a
prefix of a stream. Do not apply an exact length restriction there.

## Proof

Extend the [existing consumer](../../lean/FieldBinding.lean).

* `width` inverts a successful decode, allowing an initial accumulator
  and an arbitrary trailing packet. This direction covers every accepted
  input, including records from other writers.
* `headers` charges two disjoint bytes for every field. Split the payload
  and suffix at every nested header and include ancestors of an error.
  Summing payload lengths would incorrectly count overlapping views.
* `preserves` proves that preflight gives exactly the previous decision
  for every report, packet, depth and slot count. This transports the
  previous publication, refusal and approved writer theorems.
* `called` characterizes decoder entry, including failures within the
  packet. `decoderBound` bounds its input by four times the current
  source length plus six. Even without a terminal, every eight-byte
  step that could append a field fits within the scanned field count.

Keep the transitive axiom check allowing only propositional extensionality.
The model uses natural numbers. A matching length must fit the Rust
slice length type. The Rust test checks the largest representable value
and rejects wrapped counts. The mapping assumes the reviewed decoder
consumes eight bytes per descriptor.

## Replay

Run `python3 -IB -m unittest discover -s tests -p test_limited_binding.py`
for the [regressions](../../tests/test_limited_binding.py) and `make check`
for the [offline campaign](../../tools/limited_binding.py). Preserve
every previous packet, continuation trial, control, view and verdict.

The [Rust driver](../../profiles/field_wire/within.rs) observes entry to
the same wire decoder only during each bounded call. It rejects a second
entry and checks the length passed in. Compare all 91,446 observations
with the Python reference and the Lean bit stream appended to the
986,000-byte decision and payload transcript. The last two bits are
zero padding. Require both optimization levels, including each previous
control and a receiver with just the length guard disabled.

The strict path makes 71,414 decoder calls. The disabled guard preserves
all decisions, views and blocking locations, but admits 2,372 additional
shortened packets to the decoder. Compare 29 more probes including
every cut of a two-field record, concatenated records, same-size framing
errors, the large record, a truncated variant and a blocked traversal.
Require zero entries for the three long packets with preflight. The
disabled guard returns 120,000 descriptors from the decoder on the first
before the caller rejects them. I1 binds routes, stress outcomes and the
closed Rust variants in the existing `sequence.limited` measurement.

## Limits

L2 and L4 cover the current borrows and report. L6 counts logical packet
bytes and descriptor steps. Exclude network reception, caller-owned input
storage, allocation capacity, allocator failure, physical stack use and
elapsed time guarantees. The current source itself may be large.
Extraction, the compiler, target, standard library and instrumentation
remain trusted. No public admission or qualification change follows.
