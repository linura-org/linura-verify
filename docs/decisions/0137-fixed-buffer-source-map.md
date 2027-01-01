# 0137 · Bind fixed-buffer method spans and guarded reads

## Decision

A15 extends the [B2 expression checker](../../tools/buffer_program.py)
instead of scanning for expected substrings. A public length field and a
store after advancing the length can contain all those substrings. Parse
the closed method grammar once per projection and take exact byte ranges
from the same tokens. The diagnostic names only the reviewed program.
Its projection digest binds the declared method shape. It cannot certify
an alternate source by itself.

The new `buffer.reads` measurement binds each method span, source, program,
read guard, expected decision and proof to `buffer.correspondence`. The real
[fixed buffer](../../profiles/buffer/fixed.rs) reads the visible slice.
We also check a direct subscript guarded by an index below the published
length. Lean distinguishes an out-of-bounds trap from a returned absence.
For every accepted read and every index it proves agreement with the
fixed-buffer model. Rejection cases change the bound to capacity, permit
equality, fix the index at zero or bypass the visible view.

## Acceptance and limits

Run `make check`. The existing native driver compiles the alternatives and
executes the accepted equivalent at both optimization levels against the
same byte corpus. The old program inventory, scanner composition and
rejection controls remain required. Run
`python3 -I -B tools/buffer_source_map.py .` for the diagnostic.
The CLI and tests require the real profile.

The parser, projection, generated controls and driver remain trusted for
the experiment. The theorem covers the extracted read operation. It does
not verify Rust parsing, compilation, allocation or arbitrary methods.
There is no admission or release qualification change.
