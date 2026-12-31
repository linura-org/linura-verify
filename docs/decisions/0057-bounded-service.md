# 0057 · Bound the wait for an accepted FIFO item

[C1](0046-fifo-histories.md) asks whether completed calls admit a legal order. A full queue can satisfy that contract while a producer repeatedly tries to push and no consumer ever runs. C2 asks when an item already in the queue will be removed. It introduces a scheduling premise separately from the safety check.

## Contract

The [model](../../lean/FifoProgress.lean) starts with one bounded FIFO of natural numbers. The scheduler selects exactly one action per abstract tick. A tick may be idle, attempt a tail insertion or service one dequeue. Each attempt finishes atomically and reports the C1 response. Service on an empty queue returns no value. A rejected insertion takes a tick and leaves the queue unchanged. The `refines` theorem checks every non-idle transition against C1's `Step` and shows that idle leaves the state unchanged. `bounded` preserves the initial capacity bound.

Choose a positive integer k. After a successful push, require at least one service tick in **every sliding window of k future ticks**. This assumption concerns the scheduler's choices. It does not specify which value a dequeue returns. No service is required before or during the push. In particular k = 1 permits the push itself and requires a consumer at the very next tick.

If n items are ahead of the accepted occurrence, service takes at most (n + 1) × k ticks. A successful push had room, so the bound is at most capacity × k. The clock includes idle ticks and failed attempts. It has no conversion to wall time.

For example, consider capacity three, two earlier copies of 7 and an accepted push of a third 7. Let k be two. The following actions attain the six-tick bound.

| Tick after admission | Action | Queue after the tick |
| --- | --- | --- |
| 1 | Reject 8 at capacity | 7, 7, 7 |
| 2 | Remove the first 7 | 7, 7 |
| 3 | Accept 9 | 7, 7, 9 |
| 4 | Remove the second 7 | 7, 9 |
| 5 | Idle | 7, 9 |
| 6 | Remove the target 7 | 9 |

## Proof

- `waiting` shows that any sequence without service preserves the queued prefix and its successful-pop count. Later arrivals join the tail. They cannot overtake the target.
- `firstExact` locates the first service in a window or establishes its absence. `progress` inducts on the preceding items. Each service removes one predecessor until the target is at the head. `Delivered` checks the value and the exact successful-pop rank, so an earlier equal value cannot discharge the claim.
- `afterPush` applies this result to any successful push on a clock satisfying the future-window premise. The clock can continue indefinitely. `starvation` proves that an always-offering producer can keep the same initial item waiting forever on a full queue of capacity one.
- `checkExact` proves both directions of the finite window test. `monitored` applies the result to an observed prefix long enough to contain the rank bound. A prefix shorter than k can satisfy the window test vacuously. The deadline check prevents that prefix from implying service.

## Reproduce

Run `make design` for the [regressions](../../tests/test_fifo_progress.py) and `make check` with the [pinned tools](../../CONTRIBUTING.md#local-checks) for the kernel checks and comparison. Retain the `c2.service` benchmark row with the tested revision. The [Lean driver](../../lean/FifoProgressTests.lean) audits the transitive axiom inventory with only `propext` allowed. It checks every generated action against C1. The [Python driver](../../tools/fifo_progress.py) marks the queued occurrence in a deque and measures consecutive ticks without service independently of the Lean sliding-window test. Compare the exact removal tick, every popped value and the final queue through the deadline or the end of the available prefix, whichever comes first.

The 4,764 exhaustive cases vary capacity from one through three, every admissible initial rank and k from one through two. All initial values and the target are 7. Enumerate every schedule through the rank deadline over idle, service, offer 7 and offer 11. Twelve additional controls include a 32-tick deadline, initial rejection, an incomplete prefix with an observed removal and a missed window straddling two disjoint blocks.

| Result | Cases | Meaning |
| --- | ---: | --- |
| `covered` | 327 | The deadline prefix is complete, the service premise holds and the target was served in time. |
| `gap` | 4,442 | A complete window lacked service. The item may still have been removed. |
| `short` | 3 | The prefix ends before the deadline. The comparison withholds coverage even if it observes the target. |
| `full` | 1 | The initial push failed. No occurrence was admitted. |
| `invalid` | 3 | Capacity or k is zero, or the initial queue exceeds capacity. |

## Limits

Trust the model, kernel, test transport and reviewed comparison code. The scheduler premise is stronger than eventual service. The theorem covers the wait for an accepted occurrence in a sequential machine. It does not prove that a pending operation will acquire a lock, that a particular producer or consumer will run, or that a host scheduler provides a time bound. Cancellation, weak memory, partial operations, trace integrity and correspondence to a concurrent implementation remain open. No result authorizes public admission or release. Shared driver registration affects checker identity. Follow the [migration procedure](0010-local-trust.md#migration-and-evaluation) before reusing prior evidence.
