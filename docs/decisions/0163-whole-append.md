# 0163 · Refuse an oversized batch before the first push

## Decision

Keep the [bytewise B2 API](0041-fixed-buffer.md) and its existing
[buffered scanner](0124-buffered-scanner.md) unchanged in meaning.
Provide a [separate Rust caller](../../profiles/whole_append/append.rs)
for a batch that must be accepted in full. Use the published length to
compute remaining space. This avoids adding two arbitrary Rust lengths.
Only an eligible batch enters the forward push loop.

Consider a capacity of four and a published empty field `00 00`. Trying
`01 00 78` byte by byte can report failure after publishing `01 00`.
The original success at cursor two changes to a short payload. A later
empty field no longer fits. Whole-batch refusal leaves the cursor, bytes
and available space unchanged. The later empty field succeeds.

## Contract

The [caller proof](../../lean/WholeAppend.lean) works for any capacity,
valid initial state and batch. Instantiate the [projected push and
view](0111-fixed-buffer-program.md) rather than assuming byte insertion
succeeds. The remaining-space test guarantees that every requested byte
is accepted, in order, and the final length grows by exactly the batch
size. Empty batches always succeed. Refusal returns the very same state,
including unexposed slots, so a later retry is independent of the refused
input.

The [composed result](../../lean/BufferedScanner.lean) checks the selected
published view and linked decoder and scanner. On refusal the entire
original parsing report remains available. On success every reported
field comes from the post-operation view. The sum of modeled push and
parse work is bounded by three times the batch length plus eight times
the final length plus one. This counts the existing models' work units.
The caller's preflight and host timing are outside this sum.

## Reproduction and limits

Run `python3 -IB -m unittest discover -s tests -p test_whole_append.py`
for regressions and `make check` for the integrated campaign. The previous
5,400 pipeline decisions remain mandatory. For the same fifteen projected
buffers, independently check four preflights in each of two iteration
orders. The three accepted buffer projections pass only with the
remaining-space test and forward iteration. Join the two matrices on
the actual buffer program and ordering.

The [Rust driver](../../profiles/whole_append/scan.rs) uses the reviewed
buffer, selector and scanner. Compare receipts, published bytes, all
reported fields, payload addresses and terminal outcomes after every
operation at optimization levels 0 and 3. Cover 18,070 three-batch traces
including the whole prior scanner corpus, every initial size at the six
fixture capacities, empty and oversized batches, malformed fields,
nested failures and every byte on both sides of refusal. The approved
caller refuses 20,763 times. A refused second batch is followed by 3,418
successful nonempty retries.

Checking total capacity instead of remaining space changes storage on
3,873 refusals. Skipping the preflight changes it on 6,731. Reversing
the reviewed traversal preserves every acceptance bit but changes
7,512 scanner reports. The [driver](../../tools/whole_append.py) binds
the source, two decision matrices, upstream evidence, exact operations
and all eight transcripts in the `sequence.whole` measurement.

This is single-owner, safe Rust on normal return. Trust the closed source
projection, standard library iteration order, harness and compiler.
The proof gives no concurrency, unwind, allocator or persistence guarantee.
No admission decision, R0 profile or qualification requirement changes.
