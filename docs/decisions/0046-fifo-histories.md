# 0046 · Check bounded FIFO histories against a sequential contract

## Decision

Start L5 with the safety question for one complete history. Could a single initially empty queue of the stated positive capacity have produced every observed result in an order consistent with real time? [C1](../../lean/FifoHistory.lean) checks this question for calls observed under sequential consistency. It assumes one global event sequence, with each thread invoking its next call only after the previous call returned. Linearizability adds the requirement that a completed operation must precede every operation invoked after it returns, including operations on other threads.

The model uses distinct natural numbers for invocation and response positions. Gaps are allowed. Each operation has a unique ID, a thread ID, both positions and a typed action with its observed response. Input row order has no scheduling significance. The checker rejects ties, reversed intervals, duplicate IDs and overlapping calls on one thread. The empty history is legal for any positive capacity.

| Observed action | Required state | Next queue |
| --- | --- | --- |
| Successful push of `x` | Space remains. | Append `x` at the tail. |
| Failed push of `x` | The queue is full. | Unchanged. |
| Pop returns `x` | The head equals `x`. | Remove the head. |
| Pop returns no item | The queue is empty. | Unchanged. |

Payloads are natural numbers. Zero is a value. Equal values may occur more than once. Two successful removals of 7 require at least two successful insertions of 7.

## Proof

A sequential explanation must permute all the original calls, including their responses. In the proposed order, no later operation may have returned before an earlier operation started. The ordered calls must refine the FIFO relation above. The inductive `Step` and `Run` relations specify this independently of the executable search.

| Lean result | Meaning |
| --- | --- |
| `stepExact`, `replayExact` | The executable transitions agree with the relational contract in both directions. |
| `bounded`, `fifo` | A legal run from a bounded queue stays within capacity. The initial queue followed by all successful pushes equals the successful pops in order followed by the final queue. |
| `noExtraRemoval` | For every payload in a linearizable history, the number of successful removals is bounded by the number of successful insertions. |
| `ordersExact`, `searchExact` | Insertion at every position enumerates exactly all call permutations. Search succeeds exactly for well-formed linearizable histories. |
| `precedence`, `witness`, `feasibleOrder` | A returned order respects every non-overlap constraint, reuses every call once and has a legal bounded final state. |
| `feasibleExact`, `impossibleExact` | The diagnostic distinguishes existence from exhaustive failure within the supported domain. Only well-formed inputs within the bound can be classified as impossible. |

The theorems about the sequential contract and search hold for arbitrary finite typed histories. Search materializes up to `n!` orders. The development diagnostic checks length before enumeration and returns `unsupported` above six calls. For at most six calls it returns `invalid` on a malformed interval history or zero capacity, `feasible` with an order on success, and `impossible` after exhaustive failure. An interrupted or incomplete comparison fails the build.

## Reproduce

Run `python3 -I -B examples/fifo_history.py`. In [the example](../../examples/fifo_history.py), a pop overlaps the push it observes. Moving the pop's response before the push begins rules out that observation. Adding a second successful pop of the single item is also impossible. Adding a second successful insertion makes both pops feasible.

Run `make design` for the [offline regressions](../../tests/test_fifo_history.py). With the pinned tools, `make check` compiles the model, audits transitive axioms against the `propext` allowance and runs the [executable comparison](../../tools/fifo_checks.py). The `c1.histories` benchmark phase includes compilation, corpus generation, Lean execution, independent classification and witness checks.

- Each of two threads invokes one push and one pop. Thread zero pushes 0 and thread one pushes 1. Shuffle their two four-event streams in all 70 orders that preserve each thread's order. Use capacities one and two. Vary both push results and both pop results over the complete set of 36 response tuples for this alphabet. Of these 5,040 histories, 332 are feasible and 4,708 are impossible.
- Include 21 controls for malformed inputs, reversed storage order, non-greedy choices, time constraints, capacity, duplicates and the six-call boundary. Across both groups expect 339 feasible, 4,715 impossible, six invalid and one unsupported result.
- Lean receives only typed histories. The [Python checker](../../tools/fifo_history.py) sweeps the original global event order. At a response it explores which pending calls could have taken effect up to and including that call. It merges states with equal queues and equal pending IDs. It checks each Lean witness independently, allowing multiple legal orders.

## Limits

These are complete synthetic histories. No operation remains pending. No scheduler fairness, wait bound, deadlock freedom, starvation freedom or progress guarantee follows. A thread might never return in a real implementation. Progress needs its own model of pending calls and explicit fairness assumptions. Weak memory, cancellation, ownership, race freedom and correspondence to a queue implementation remain open.

The consumer would need to establish trace integrity, completeness, capacity and initial state before relying on any concrete observation. The harness executes only reviewed local inputs. It has no production replay or qualification authority. The build driver participates in the pinned checker identity, so follow the [migration procedure](0010-local-trust.md#migration-and-evaluation) for policy-bound use.
