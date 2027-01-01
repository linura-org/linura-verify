# 0063 · Connect controlled Rust queue observations to C1

> **Current cross-reference.** C3 records executions for the [C1 history check](0046-fifo-histories.md). The [C4 experiment](0105-observed-cancellation.md) adds actual withdrawal and late delivery.

## Scope

[C1](0046-fifo-histories.md) classifies a supplied history. This experiment runs a [bounded Rust queue](../../profiles/queue/bounded.rs) and derives histories from its responses. The queue holds a mutex around each complete operation on a deque. Capacity zero is rejected. A rejected push returns its item. A poisoned lock stops the experiment.

The [driver](../../profiles/queue/schedule.rs) launches two scoped threads sharing one initially empty queue. Each worker pushes its own byte and then pops. A synchronous channel handshake controls three events per request. The worker receives the invocation, performs one entire queue operation on its next turn and sends the saved response on its last turn. The timestamps describe this request interface. Calls to the inner mutex methods are serialized. Overlapping requests can have results waiting for delivery.

The two six-event streams have 924 order-preserving interleavings. Run every interleaving with capacities one and two. The response record has four bytes in worker order. Each worker contributes a push flag and a returned item or the empty sentinel 2. Items are restricted to 0 and 1. The encoder rejects an unexpected payload of 2 before encoding an empty result. Zero remains an item.

## Checks

Run `make check` with the pinned tools. The [consumer](../../tools/queue_schedule.py) requires identical transcripts from checked-overflow Rust builds at optimization levels 0 and 3. It reconstructs the event times and subjects independently from the scheduling plan.

1. Check every response against the actual order of execution turns. Swapping two overlapping pop responses can leave a feasible history while contradicting the selected order.
2. Run the existing Lean search on all 1,848 complete histories. Compare the independent Python event sweep and verify every returned order without requiring the same choice among several feasible orders.
3. For a history with a single accepted push, make both pops report that item. Require exhaustive refusal from both checkers.
4. Bind the input schedule, source, checker, compiler settings and transcript across the Rust and history measurements. A missing reply, crash, timeout or incomplete measurement withholds the comparison.

## Limits

The scheduler, channel protocol and trace reconstruction are trusted. These finite observations give no guarantee about other workloads, weak memory, contested lock acquisition, unscheduled operations, progress or fairness. They do not prove Rust-to-Lean correspondence. The driver changes the local checker identity. Follow the [migration procedure](0010-local-trust.md#migration-and-evaluation) for policy-bound evidence.
