# 0129 · Preserve nested scanner results through terminal serialization

## Decision

[A12](0121-result-patterns.md) reconstructs the original success or failure
from a logical tuple. Extend the result through the final six bytes of the
[scanner driver](../../profiles/parser/repeated.rs). Keep the existing hash
of the complete caller, its match projection and all seven differential
programs. A checked match alone cannot detect a byte-order error or silent
truncation in the caller.

## Checked boundary

The [match definitions and audit](../../lean/ResultKernel.lean) serve the
original [pattern entry point](../../lean/ResultPatterns.lean) and a
[terminal consumer](../../lean/TerminalWire.lean). A terminal record is one
tag, one depth and four little-endian cursor bytes. The receiver takes
exactly six bytes and checks the tag and any success depth using the
original restoration rule. It never consults the input or scanner report.

For any grammar derivation the reported failure depth is at most the
initial depth. The position theorem puts the cursor at the input end on
success and strictly before it on error. With a byte depth and input
length below 2³², both fields therefore fit. The approved encoding
round-trips through a separate receiver for every such scan, preserving
the grammar and position judgment. Above the cursor limit the checked
conversion cannot produce a complete record. The Rust fixture calls
`unwrap` and can panic on an artificial out-of-range cursor. The capture
of that panic in a control grants no runtime recovery guarantee.

## Reproduce

Run `python3 -I -B tests/test_terminal_wire.py` for the
[protocol controls](../../tests/test_terminal_wire.py) and `make check`
for both toolchains. The [driver](../../tools/terminal_wire.py) extracts
the approved two writes and varies three choices independently. Check
tag order, endianness and narrowing mode for all 270 match projections.
Exactly 27 of the 2,160 pairs pass. Preserve the existing transitive
axiom policy and require the exact result-pattern measurement.

Compare the extracted Rust statements and Lean encodings with a byte
oracle for 48 boundary probes at Rust optimization levels 0 and 3.
Include the largest 32-bit position and its successor. Reject incomplete
and oversized records, tags for views or unknown variants, and a success
with nonzero level. On all 16,153 scanner cases, changing byte order
alters 2,372 transcripts and swapping tag and level alters 11,847.
An unchecked cast agrees throughout this corpus and fails at the
additional boundary. Preserve every byte of earlier field emissions.

The model assumes extraction fidelity, standard Rust integer operations
and the existing scanner contract. This addresses terminal records only.
It leaves the serialization of individual view records, arbitrary host
lengths, compiler preservation and independent release qualification open.
