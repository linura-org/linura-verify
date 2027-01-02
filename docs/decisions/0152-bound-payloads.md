# 0152 · Validate a decoded field report against the current source

## Problem

The [A14 wire reader](0142-field-wire.md) recovers a sequence of
metadata and one terminal. It deliberately works without the source.
For bytes `01 00 61 02 00 78 79` at depth zero a syntactically valid
report could name a second header at offset four. The in-bounds test
alone can also miss a substitution, such as repeating the first header.
Dropping the second field still allows a matching prefix and the same
success cursor. None of those reports describes this parse.

A stronger contract is possible when a consumer has the current byte
slice and depth. Decode exactly one record, rescan that slice and require
the same number of fields, pairwise depth, absolute offset and size in
order, and the same terminal. Include error kind, depth and cursor.
Only then return the current scanner views. Never borrow by indexing
with offsets from an unverified packet.

## Composition

The [receiver](../../profiles/field_wire/receiver.rs) and
[checked caller](../../profiles/field_wire/binding.rs) share the
[packet decoder](../../profiles/field_wire/packet.rs). The standalone
stream still checks count-free decoding. The checked interface requires
an exact record boundary, including rejection of trailing packets.
Returning a matching parse failure exposes just the genuine preceding
fields, including ancestors of the first invalid child.

The [model](../../lean/FieldBinding.lean) connects the
[wire kernel](../../lean/FieldWireKernel.lean) with the
[linked scanner](0119-linked-scanner.md).

- `zipped` proves that comparing pairs and requiring an equal count is
  equivalent to ordered field equality. Pairwise comparison alone stops
  as soon as either sequence ends.
- `exactReport` characterizes all accepted packets under the required
  checks. The reader must consume the entire packet and reproduce every
  field and the terminal.
- `sound` recovers the grammar and position on the current input. For
  every accepted field it supplies a genuine bounded payload span and
  proves each byte read agrees with the original slice at the absolute
  payload offset.
- `receives` proves that every approved linked scanner and writer
  produces an accepted packet at byte depth on inputs below 2³² bytes.

Audit all four roots with only propositional extensionality allowed.
The [projection](../../tools/field_binding.py) recognizes the complete
reviewed Rust caller and the five single omitted checks by restoring
each candidate edit to the reviewed bytes. Only the complete checker
is acceptable. This small, closed source interpretation, the compiler,
standard library, harness and mapping of Rust borrows to spans remain
trusted. A new caller needs separate review.

## Replay

Run `make check` with the repository pins on Linux x86-64 GNU.
Keep the existing Group 7 sequence comparison and all its controls.
The [Rust driver](../../profiles/field_wire/borrow.rs) checks pointer
identity against the current input for every valid view, including
empty slices, and emits each length and payload. Compare the Lean and
Rust outputs independently against absolute-index Python observations.
Check every candidate at Rust optimization levels 0 and 3 with overflow
checking. Run `python3 -IB tests/test_field_binding.py` for the
[framing and drift tests](../../tests/test_field_binding.py).

Each checker receives 16,153 genuine reports and 57,633 modified packets.
The correct receiver rejects every change. The following counts are
additional matches for a checker with the indicated clause removed.

| Omitted check | Extra matches | Change to the original |
| --- | ---: | --- |
| Count | 2,372 | Drop the last field |
| Depth | 2,372 | Flip the first depth's low bit |
| Offset | 2,372 | Flip the first offset's low bit |
| Size | 2,372 | Flip the first size's low bit |
| Terminal | 48,145 | Change the cursor, tag or active fault depth separately |

The 4,313 fields account for 337,246 observed payload bytes, including
overlapping parent and child views. Retain the I1 `sequence.payloads`
measurement with `sequence.reports`, the linked components and the
original corpus. The 850,385-byte probe file and each output stay within
the one MiB experiment limit. This finite envelope proves no general
physical memory or time bound.

Metadata equality cannot establish historical byte identity. At depth
zero `01 00 61` and `01 00 62` have identical metadata. The receiver
returns the payload from the supplied slice in either case. This is
an experimental L2 and L4 composition. Independent reproduction, a full
Rust translation proof, L6 physical limits, admission and production
qualification remain open.
