# 0081 · Count live parent continuations during nested parsing

> **Current cross-reference.** D6 counts saved parent continuations for [A14 parsing](0055-field-sequences.md). Converting that count to stack bytes requires a target-specific D7 budget.

## Decision

[Field sequences](0055-field-sequences.md) count work and report the first failing field. A parser that traverses thousands of siblings can do substantial work with only one suspended parent. Check the maximum number of simultaneously saved suffixes for the same traversal.

A continuation contains the parent's remaining slice, absolute position and depth. The active sequence is separate. At positive depth, after a valid header, save the suffix before entering the payload. This includes empty payloads and empty suffixes. At depth zero skip the opaque payload without saving a frame. A successful child returns its frame before processing the suffix. A child fault ends the traversal at that fault. No later sibling consumes capacity.

For `00 00 00 00` and depth 255, the two empty children use one slot in succession. For `04 00 02 00 fe ff` at depth two, a slot limit of one blocks the second descent. Two slots allow the parser to report length overflow at offset four. Capacity exhaustion and a malformed field are distinct outcomes.

## Proof

The [Lean model](../../lean/SequenceFrames.lean) reads the successful headers in the existing report, including diagnostic ancestors. With root depth `D`, a header at remaining depth `d+1` enters a child with `D-d` saved suffixes. The peak is the maximum of these counts, starting at zero.

The separate `Bounded` grammar carries available slots. Its child rule consumes one slot. Its sibling rule uses the parent's full budget. `erase` recovers the original grammar from any bounded derivation. `necessary` and `sufficient` relate these rules to the maximum over the header list. In particular a successful child and its suffix combine by taking the larger of the child's peak plus one and the suffix peak.

`exactPeak` gives the least capacity for the exact fields, cursor and fault returned by `FieldSequence.parse`. This holds for arbitrary finite slices and natural depths. The peak cannot exceed the declared depth, and twice the peak cannot exceed the input length. Nested empty fields attain both bounds. `withinBudget` checks an existing parse result. It cannot restrict the physical resources consumed while computing that result.

## Offline experiment

Run `make design` for the [regressions](../../tests/test_sequence_frames.py) and `make check` with the pinned tools. The [Lean driver](../../lean/SequenceFramesTests.lean) audits the model and pure record encoder with the existing `propext` allowance. The [Python comparison](../../tools/sequence_frames.py) sweeps the absolute ends of enclosing payloads from the original parser oracle. The [iterative Rust implementation](../../profiles/frames/bounded.rs) uses the existing checked single-field parser and an explicit array of 255 optional continuations for the byte-depth profile. It checks the slot budget before saving a suffix. The [driver](../../profiles/frames/replay.rs) compares the unrestricted byte-depth run with the exact-budget run, including every field and the final diagnostic.

* Replay the original 16,153 cases plus 50 depth, sibling and fault cases. These 16,203 trials have 16,199 distinct inputs. Four trials reach 255 saved frames. Of 15,874 malformed messages, each retains its diagnostic prefix at sufficient capacity.
* Match both pinned Rust optimization levels and Lean against the same reference bytes. All 1,954 trials with a positive peak must withhold the report at one slot less.
* Keeping the ordinary report fixed, ignoring empty children changes 475 peaks. Counting total descents changes 305. Substituting configured depth changes 11,277.
* Bind the three phases `frames.model`, `frames.stack` and `frames.controls` to the same sources, tool settings, inputs, transcripts and counts.

The array reserves space independently of occupancy. Slot counts exclude the current sequence, output storage, input storage, compiler frames and runtime overhead. No native stack, heap, timing or general Rust correspondence guarantee follows. The harness and host remain trusted for the observations. No admission or release decision uses this diagnostic. For policy-bound evidence follow the [checker migration procedure](0010-local-trust.md#migration-and-evaluation).
