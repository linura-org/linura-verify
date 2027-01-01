# 0142 · Recover ordered fields and terminal status from scanner reports

## Decision

[The A12 result reader](0129-terminal-wire.md) recovers the last six bytes
of a report. It cannot tell whether earlier fields were reordered, dropped
or written with the wrong byte order. For example, the input
`01 00 61 02 00 78 79` at depth zero emits two fields at offsets zero and
three. Writing the second field first leaves the success cursor at seven.
A receiver using only the terminal would accept the same answer.

Compose the [linked scanner](0119-linked-scanner.md) with the actual
[report loop](../../profiles/parser/repeated.rs). Keep the existing pin
on the entire caller. Project visitation order, offset and size endianness
and both narrowing operations. Keep the payload identity assertion, tag
and depth emission fixed. An unmodeled loop or helper edit requires
review. The original terminal command still runs. Its
[definitions and transitive axiom checks](../../lean/TerminalKernel.lean)
are shared by both consumers.

## Framing and proof

Each field uses tag 3, a one-byte depth, a four-byte absolute header offset
and a two-byte payload size. Both numbers use little endian. One six-byte
terminal ends the report. The format transmits metadata, excluding payload
bytes and the model's work counter. The terminal distinguishes success
from short headers, overflowing lengths and short payloads.

[FieldWire.linked](../../lean/FieldWire.lean) starts with the approved
decoder, scanner, result mapping and both writers. For any byte depth and
input shorter than 2³² bytes, it recovers the ordered fields, failure or
success, and exact cursor. It preserves the grammar, position and original
byte bounds even after a nested failure. Induction on the grammar bounds
every field depth. The original header and span facts give the offset and
size bounds. The serializer therefore needs no truncation assumption.

The reader takes no field count. For any additional bytes, consuming one
report returns those bytes untouched. Its exact encoded size is eight times
the number of fields plus six. The batch lemma composes that property over
arbitrary lists of reports. The Lean executable consumes the requested
number of reports and rejects a missing, invalid or trailing suffix.
A separate [safe Rust receiver](../../profiles/field_wire/receiver.rs)
uses checked slice splitting and consumes the stream until exhaustion.
Neither receiver needs the original scanner input or a position oracle.
Syntactic decoding alone cannot establish that an offset is genuine for
a particular input. Compare all fields against the original semantics.

## Reproduction and limits

Run `make check` with the repository toolchains. The existing group 7
sequence job runs [the new comparisons](../../tools/field_wire.py).
Compare both receivers with the unencoded absolute-index oracle across
16,153 reports containing 4,313 fields in 131,422 bytes. The transcript
is the one checked against Lean and Rust at optimization levels 0 and 3.
Exercise 31 exact-record probes, including every proper prefix of a
two-field failure, invalid tags, illegal success depth and trailing data.

Only one of 32 loop layouts is admissible. Reversing the iteration order
changes 595 reports. Reversing offset or size endianness changes 595 or
1,767 respectively. All terminal bytes remain unchanged. Unchecked casts
agree throughout the scanner corpus. Check the 16 distinct write bodies
on seven additional boundary cases, including the first values outside
each integer width. Caught conversion panics in these artificial probes
give no recovery guarantee. The `sequence.reports` measurement binds
the linked and terminal measurements, exact receiver, layouts, inputs,
reference values and controls. Run the
[focused regressions](../../tests/test_field_wire.py) with
`python3 -IB -m unittest discover -s tests -p test_field_wire.py`.

This is an experimental A14 result at L2, L4 and L6. Trust remains in
the closed Rust projection, standard library, compiler and harness.
The theorem concerns the modeled reader and writer. Rust results are
finite differential observations. The byte count gives no physical
stack, heap or timing guarantee. There is no R0 support expansion,
independent platform reproduction or qualification change.
