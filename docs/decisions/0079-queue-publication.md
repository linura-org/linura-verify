# 0079 · Check publication and slot reuse in a one-slot queue

> **Current cross-reference.** C5 concerns publication and reuse of a slot. A [C1 history](0046-fifo-histories.md) alone cannot establish the memory-order assumptions.

## Question

A successful [C1](0046-fifo-histories.md) value replay can miss a replacement by another occurrence of the same item. The [controlled queue](0063-observed-queue.md) serializes mutex operations. To isolate the ordering question, use a separate single-producer, single-consumer slot with three atomics. Can the consumer see a different payload generation after it sees the expected ready generation?

## Protocol and assumptions

Generation zero initializes the payload and both counters. In round `i` starting at zero, the producer waits until it reads free generation `i`, writes a relaxed payload containing generation `i+1` and its byte together, then publishes ready generation `i+1`. The consumer waits until it reads that ready generation, reads the relaxed payload once and returns free generation `i+1`. Each counter has one writer. Each non-initial observed counter value identifies one exact write. Generations never wrap.

Consider finite completed rounds. Project each thread's order onto its payload accesses. A release store and its matching acquire load add an edge from the producer's write to the consumer's read in that round. The return handshake adds an edge from that read to the next write. Either half relaxed removes the corresponding edge in this model. Close these relations transitively. Assume one payload modification order starting with initialization and following the producer, atomic reads of those writes, and coherence in both directions. Successive reads cannot move backward in modification order. Failed polling loads are outside the projection.

## Checked result

[Lean](../../lean/QueuePublication.lean) proves that a single read in round `i` is coherent with all writes exactly when its source version lies in the following interval, for `0 ≤ i < n`.

| Bound | With the matching handoff | Without it |
| --- | --- | --- |
| Lower, publication | `i+1` | `0` |
| Upper, reuse | `i+1` | `n` |

With both handoffs the version is unique. For any finite stream of item values, the induced pairs of successful pushes and pops satisfy C1's one-slot `Run` and finish empty. The trial checker requires exact ready and free sequences and checks the read stream for coherence. `Trial.replay` connects the successful coherence check under both edges to C1 replay. The order and intervals in this projection are synthetic. The theorem concerns the canonical action sequence only. It makes no claim about invocation times, arbitrary histories, pending operations, fairness or completion.

Remove a ready edge and the initial payload can survive publication in the model. Remove a reuse edge and both reads can observe the second write. Changing the two items from 7 and 9 to 7 and 7 preserves the wrong version while hiding the error from value replay. These are witnesses in the stated abstraction. Their realizability on any specific machine remains open.

## Offline experiment

Run `make check`. The [safe Rust fixture](../../profiles/publication/handoff.rs) uses two scoped threads, release/acquire on both counters and one stamped relaxed word. Compare the pinned checked-overflow builds at optimization levels 0 and 3. Both must return all 258 handoffs, including every byte and consecutive equal values. Check both observed counters, payload generation and byte. A timeout or missing entry fails the experiment. Require the reviewed source digest because replacing an acquire with a relaxed load can leave the host transcript unchanged.

The [independent checker](../../tools/queue_publication.py) expands six events per round and computes their predecessor sets. It compares all reads to the ordered writes and previous reads, then uses C1's Python transitions. [Lean](../../lean/QueuePublicationTests.lean) checks the interval formulation, read monotonicity and C1 replay. Keep the existing axiom allowlist of `propext`.

* Enumerate all 16 order choices and every source-version sequence for zero through three rounds. Test distinct values and all equal values, counting each empty case once.
* Add six invalid cases covering wrong or missing counter generations, a missing item and an out-of-range version. Include the observed stamped Rust stream once after requiring identical transcripts.
* Require agreement on all 2,423 classifications. Expect 113 exact streams, 1,716 forbidden by coherence, 294 wrong FIFO outcomes, 294 wrong occurrences hidden by equal values and six invalid inputs.
* Bind both measurement phases, `c5.handoff` and `c5.coherence`, to the same reviewed inputs, tools, case bytes, transcript and counts. Keep the C1 permutation search bound unchanged.

This is an experimental partial memory model. It excludes other threads and interference, mixed-size accesses, non-atomic payloads, fences, wraparound and general Rust or hardware memory semantics. The compiler, target, runtime and trace reconstruction remain assumptions for the observations. No correspondence proof connects the source or binary to the model. No release or admission decision consumes this result. The native harness change affects local checker identity. Follow [migration and evaluation](0010-local-trust.md#migration-and-evaluation) for policy-bound evidence.
