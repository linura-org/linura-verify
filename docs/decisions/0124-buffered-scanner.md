# 0124 · Scan the published prefix after bounded pushes

## Decision

A client that supplies the entire incoming batch can report a field
completed by bytes the buffer rejected. One that supplies the entire
backing array can instead read unfilled slots. Keep both controls and
require a [Rust view selector](../../profiles/buffered/input.rs) that
borrows only the current published prefix.

Compose the [B2 operations](0111-fixed-buffer-program.md) with the
[A13 decoder and A14 scanner](0119-linked-scanner.md). The component
entry points keep their original commands and checks. Their shared
proofs now live in [BufferKernel](../../lean/BufferKernel.lean) and
[LinkedKernel](../../lean/LinkedKernel.lean).

## Verification

[BufferedScanner](../../lean/BufferedScanner.lean) executes the projected
push sequence from any valid byte-buffer state. The accepted client selects
the post-push view. Its length is the smaller of capacity and the sum of
the original length and attempted push count. The linked parser must
produce the entire grammar report on that view, with every field genuine.
The work bound combines the model charges for all attempted pushes and
one scan. It excludes initialization, physical memory and actual runtime.

The same relation applies from the projected empty constructor. Once
the buffer fills, appending an arbitrary suffix leaves every observation
in the scan report unchanged. This property concerns the report. The
number of rejections and the push work can increase. The transitive
axiom audit permits only propositional extensionality.

## Controls and limits

Run `python3 -I -B tests/test_buffered_scanner.py` for the
[boundary controls](../../tests/test_buffered_scanner.py) and `make check`
for the integrated experiment. The [consumer](../../tools/buffered_scanner.py)
checks both selectors crossed with all 15 buffer, 12 decoder and 15
scanner projections. Exactly 27 of 5,400 combinations must pass. Using
the attempted input fails even when every individual component passes.

The [Rust client](../../profiles/buffered/replay.rs) pushes every offered
byte and checks the rejection value and payload addresses. Compare its
published contents, rejection count, fields and terminal result at both
optimization levels against independent predictions. Cycle six capacities
over every sequence input and add 90 matched boundary cases. Of 16,243
batches, 10,367 reject at least one byte. Parsing the original batch
changes 6,051 transcripts. Reading spare bytes changes 5,432. Overwriting
a full buffer changes 6,174. Require the complete predicted transcript
in every case.

The `sequence.buffered` measurement binds both component identities, the
selector, programs, corpus, outputs, proof and driver. The scanner task
uses its own directory so the independent buffer task can run concurrently.
The Rust translation, caller wiring, compiler, host and observation
encoding remain assumptions. No admission, qualification or general
Rust lifetime guarantee follows.
