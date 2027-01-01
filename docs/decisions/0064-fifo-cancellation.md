# C4 · Cancellation at a FIFO turn

> **Current cross-reference.** ADR 0064 defines the C4 turn contract. [ADR 0105](0105-observed-cancellation.md) tests it against the observed Rust queue.

## Decision

Use the [C1](0046-fifo-histories.md) queue and a supplied atomic turn per executed operation.
A cancellation before execution withdraws the operation. After a turn the caller must
receive its original reply. This includes a rejected push and an empty pop. For example,
after a push of 7 at tick 3, a pop at 4 must see 7 even if the producer cancels at 5 and
receives its success reply only at 9. Removing either reply invalidates this trace.

Use a finite list of settled attempts over one initially empty queue of positive capacity.
Each attempt identifies a unique call and its thread, start, finish, request (an item to
push or a pop), optional cancellation, optional turn and optional reply. All event times
are distinct natural numbers on one clock. Turns and cancellations fall strictly inside
their call. Attempts on one thread must be disjoint, including withdrawn attempts.
The list orders executed turns strictly. Withdrawn attempts can appear anywhere.
A withdrawal requires a cancellation and has neither turn nor reply. A returned call
requires both a turn and a matching reply. Any cancellation must follow the turn.

## Evidence

In Lean, `settledExact` checks the two outcomes. `exactCheck` characterizes success
on typed attempts by timing, settlement and the C1 execution relation on returned
calls. `canceled` excludes early-canceled calls from execution. `retained` preserves
every executed reply in the projection. `linearizable` and `conservation` establish
C1 linearizability, the capacity bound and equality of successful pushes with
successful pops followed by the residual queue, including repeated values.
The checker returns the exact residual list on success and refuses invalid histories.
The driver checks transitive axioms against the existing propext allowance.

Run `make check`. Phase `c4.cancellation` compares Lean with a Python event sweep
using a deque and live threads. The C1 transition relation supplies legal test replies.
For two threads with one attempt each, shuffle all ordinary, withdrawal and late
sequences. Each side has two three-event variants and one four-event variant.
This gives 4 × 20 + 4 × 35 + 70 = 290 interleavings. Use capacities one and two
and pair a push with another push or a pop for 1,160 successes. Another 24 controls
include three successes and 21 refusals covering lost replies, order, identity,
time collisions, impossible results and duplicate removal. Check output indices and
queue contents, including the distinction between refusal and an empty queue.

## Limits

The theorems range over the typed model. Replay samples finite schedules. The trace
provider is trusted to report every attempt, event and actual turn faithfully. A
fabricated withdrawal that erases both the turn and reply can be indistinguishable
from a real one. The [original Rust run](0063-observed-queue.md) has no cancellation
instrumentation. A [separate worker experiment](0105-observed-cancellation.md)
checks cancellation and the final queue on the same bounded implementation. Multiple cancellations per call, pending calls, retries, fairness,
contention, weak memory and the implementation of an atomic turn remain open.
This experiment grants no admission or release qualification.
