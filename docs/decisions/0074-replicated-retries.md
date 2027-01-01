# 0074 · Replicate commands from a single writer

> **Current cross-reference.** [E7](../../ROADMAP.md#identifier-inventory) assumes a single writer assigns slots. E8 covers broader distributed protocols, including obligations beyond this replication rule.

## Decision

Use the [append recovery model](0047-prefix-recovery.md) and its [slot retry protocol](0052-log-retry.md) at every replica. A single writer assigns a complete command to each slot in one immutable order. A replica has a committed prefix and a volatile application state. All replicas use the same initial value and pure deterministic command function.

A delivery identifies a slot and payload, a publication cut, an interrupted recovery schedule and whether the receiver rebuilds its volatile state. The receiver calls the existing submit operation with its own local log. It has no reference log to consult. Only a newly stored command advances the application. An empty payload still occupies a slot. After a reboot the receiver folds the complete recovered prefix from the initial value. This can repeat computation. External side effects are outside the model.

## Claims and assumptions

The [Lean model](../../lean/ReplicatedRetry.lean) admits arbitrary application state types and finite delivery histories. Delivery can omit, repeat and reorder commands independently at each replica. For the agreement claim every delivered slot and payload must match one common writer history. Each initial log must be a prefix of that history. Each submit operation uses ordered durability and the atomic publication watermark, and completes recovery before the next operation. The model inherits the existing restrictions on storage faults.

- `stored`, `effect` and `one` connect a successful publication to one new slot and show that incremental application and reboot reconstruction give the same state.
- `preserved` gives a committed prefix extending the original prefix, with its exact application state. `agreement` proves that two replicas at the same committed length have identical logs and values, even after different deliveries.
- `batchEffect` reduces a retry sequence to the existing log semantics. `catchUp` and `convergence` then use the single-slot publication theorem for each missing command. A repair sender resends the writer's suffix in order starting at the receiver's current length. Require at least one successful publication for each missing slot. Older slots need no retransmission. Both repaired replicas then equal the same complete log and its fold.
- `checkedRepair` connects the executable premise check to that conclusion. The diagnostic has access to the frozen writer history. It checks the original prefix, every delivery and the repair schedule. It cannot authenticate a writer, and a failed premise check makes no claim about the final value.

A writer conflict illustrates the boundary. An empty replica receives slot zero containing `[1, 2]`. A second replica receives `[1, 3]` at the same position. Each local log accepts its first publish. Both lengths become one, while the two registers hold two and three. Sending the remaining suffix cannot repair the conflict. Even equal register values can hide different histories.

## Reproduce

Run `make check`. The [observer](../../lean/ReplicatedRetryTests.lean) counts commands and maintains a register, initially zero. A nonempty command multiplies the register by the first element and adds the sum of the others. An empty command resets the register. A delayed duplicate must leave both the register and the command count unchanged. A reset also makes earlier values unobservable in the final register alone.

The [Python driver](../../tools/replicated_retry.py) reuses the map of published slots, evaluates the register independently by weighting offsets from the end of the log, and predicts the longest contiguous published repair prefix. Compare each reply, committed log and application state during delivery and repair, including the initial and final states and the premise check. Replies describe local outcomes even if the network loses the response.

The 385 paired histories cover 324 reordered delivery trials, 54 repair cut trials, an empty history and six controls. The controls include a fork, a duplicate, a gap before a later publication, a stale conflict, a changed starting prefix and a different command yielding the same register. The build audits the typed transition, observer and theorem dependencies under the existing `propext` allowance. JSON conversion, the comparison driver and the host remain trusted for the diagnostic. Keep the `replica.proof`, `replica.histories` and `replica.controls` measurements together. The [regressions](../../tests/test_replicated_retry.py) run under `make design`.

This experiment assumes a fixed writer order. It establishes no consensus, leader election, network authenticity, availability under partition, eventual delivery or physical durability. The agreement proof does not authorize replay or alter the evidence store. The build inventory changes checker identity. Follow the [migration procedure](0010-local-trust.md#migration-and-evaluation) for policy-bound use.
