# 0169 · Transfer a validated frame without losing the retry position

## Decision

A14 can check a nested payload and B2 can [append a whole batch](0163-whole-append.md).
Those guarantees alone allow a caller to advance the input cursor before
storage accepts the bytes. A full destination would then skip the refused
frame on retry. Another caller can copy the next frame and report success
at the right offset. Neither a status comparison nor a length comparison
distinguishes all such callers.

Add a [safe Rust transfer](../../profiles/frame_transfer/transfer.rs) with
two exclusive arguments, a cursor into immutable bytes and an initialized
destination. Its [model](../../lean/FrameTransfer.lean) checks one call.

1. Decode one outer field at the cursor with the
   [projected decoder](0110-checked-slice-projection.md). Retain short header,
   consumed-length overflow and truncation in that order.
2. Run the [linked scanner](0119-linked-scanner.md) on the payload alone at
   the requested depth. Even depth zero requires a complete sequence of
   fields. A failure reports the first offending header relative to the
   payload, with remaining depth and reason. No later sibling or following
   outer frame can supply missing bytes.
3. Only a valid sequence reaches the remaining-capacity check. Append exactly
   its encoded bytes in order, without the outer header. Preserve every
   prior read. Advance to the exact borrowed suffix only after publication.
   An empty payload still consumes its two-byte header.
4. Any refusal on normal return preserves the entire destination and the
   original cursor. Retrying with a larger destination needs no source
   reconstruction. A later refusal cannot undo an earlier successful call.

## Evidence

The [projection](../../tools/frame_transfer.py) binds the cursor, destination,
depth and decoded field to typed roles. It rejects ambiguous names, unresolved
calls, unrecognized operations and trailing items. Its term distinguishes
which slice is scanned and copied, the depth argument and each cursor write.
The existing decoder, sequence, fixed-buffer and batch projections remain
separate. Their joint decision matrix checks 151,200 combinations. Exactly
54 pass, including the equivalent cursor renaming. These are decisions on
projected programs. The proof covers arbitrary capacities, finite inputs
and depth for every accepted combination.

The transitive axiom audit allows propositional extensionality only.
The model retains the seven-step outer bound. For payload length `m`, it
bounds nested work by `8m + 1` and twice the peak number of suspended suffixes
by `m`. Successful append uses at most `3m` push events. Those measures exclude
allocation, destruction of the report and physical machine costs.

Run `make check` with the [pinned tools](../../CONTRIBUTING.md#local-checks).
Group 7 runs `sequence.transfer` after the batch experiment. The
[Rust driver](../../profiles/frame_transfer/driver.rs) calls the transfer
twice per history and checks the returned cursor against the input's
actual suffix address and length. It reports both complete destination
views and both results. An independent byte oracle supplies the exact
transcript for the original, renamed and five deliberately incorrect
callers at optimization levels zero and three. The 18,457 histories include
17,522 retries after refusal, 809 consecutive commits and 126 refusals
after a successful call. Changing the scan slice, ignoring depth, copying
the suffix, consuming on full or retaining on success must each change a
transcript. A failed tool cannot satisfy a control.

Run `python3 -IB -m unittest discover -s tests -p test_frame_transfer.py`
for the [focused regressions](../../tests/test_frame_transfer.py).
I1 checks the exact source, projection, bindings, proof, tools, inputs,
outcomes and upstream batch measurement when reconstructing this phase.

## Limits

The guarantee assumes exclusive access and normal return. It gives no
atomicity across concurrent readers, panic, cancellation or process failure.
The grammar is deliberately closed. Extraction, compiler, standard library,
caller harness, input ownership and sufficient stack and allocation remain
trusted. Rust observations cover six selected capacities on the pinned Linux
target. The scanner allocates a report even if the destination is full.
R0 admission and release qualification are unchanged.
