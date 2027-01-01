# 0105 · Observe cancellation on the bounded Rust queue

## Decision

Exercise the [C3 queue](../../profiles/queue/bounded.rs) through a
[cancellable invocation](../../profiles/cancellation/settlement.rs).
Keep [C4](0064-fifo-cancellation.md) as the specification. A worker
owns a pending request, a withdrawn request or a saved reply. An early
cancellation withdraws the request. Even if service then visits that
invocation, it cannot touch the queue. After execution a cancellation
must leave the original reply available. A failed push retains its item.
A pop of an empty queue remains observable as an empty result.

Two [scoped workers](../../profiles/cancellation/observe.rs) use synchronous
channels. The controller waits for the worker's acknowledgement at every
clock tick before dispatching the next event. Calls may overlap while the
queue turns themselves remain serialized. Neither the scheduler nor the
worker receives any expected reply. Each response records its event kind.
After both workers finish, drain the actual queue, including repeated
values, and require it to be empty after at most two removals.

## Reproduce

Run `make check` with the pinned tools. For the Python controls alone use
`python3 -I -B -m unittest discover -s tests -p test_observed_cancellation.py`.

1. Keep all 1,184 original C4 histories and the transitive Lean axiom
   checks. The 1,160 generated successes pair a push of zero with a push
   of one or a pop. Replay these schedules in Rust and repeat the same
   290 interleavings at both capacities with two pushes of zero. Equal
   values expose lost occurrences even when payload comparisons agree.
2. In `c4.workers` require identical checked-overflow Rust responses at
   optimization levels zero and three for all 1,740 schedules. Bind
   event positions and withdrawal versus late cancellation separately.
   A withdrawal, an empty reply and a missing acknowledgement have
   different encodings. The [consumer](../../tools/observed_cancellation.py)
   reconstructs the exact C4 attempts and compares the residual queue
   against an independent Python sweep.
3. For each of the original 1,160 Rust histories require byte equality
   with the canonical inputs and results already checked by Lean. Use
   the same freshly built C4 modules for `c4.observed`. In a separate
   input directory replay all 580 equal-item histories and five negative
   controls derived from the observations. Erase a late successful push,
   a rejected push, a successful pop and an empty pop reply separately.
   Fabricate a reply to a withdrawn request. Both checkers must refuse
   each mutation.
4. Both measurements bind the same schedule, worker transcript, extra
   corpus, pinned toolchains and driver sources. The I1 reader derives
   the expected bytes from C1 transitions. A jointly substituted digest,
   omitted phase or dropped trial invalidates the measurement.

Each input record has a capacity byte, a second request (0 or 1 for a
push, 2 for a pop) and eight event slots. Worker ID times four plus
the event offset selects start, turn, cancel or finish in that order.
Each output record begins with a little-endian 16-bit index, then the
eight responses and two residual item slots. Unused slots contain 255.
Responses 0 and 1 acknowledge start and turn, 2 and 3 acknowledge early
and late cancellation, 4 confirms withdrawal, 5 confirms a push, 6 and
7 identify a full-queue rejection, 8 reports an empty pop, and 9 and 10
identify the removed item.

## Limits

These are finite observations with trusted instrumentation. They assume
the scheduler reports every attempt faithfully. They do not prove Rust
correspondence, arbitrate cancellations racing a contended mutex, cover
unbounded progress or establish fairness. The model, proof policy, C3
workload and offline verifier remain unchanged. No release gate closes.
