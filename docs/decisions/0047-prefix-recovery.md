# 0047 · Preserve the committed prefix across interrupted rollback

> **Current cross-reference.** E5 specifies the recoverable prefix. [E6](0052-log-retry.md) adds the client protocol for a lost reply.

The [L7 experiment](../../ROADMAP.md#workloads-beyond-arithmetic) models one append writer with ordered durable records. An atomic watermark names the number of committed records. A writer starts at a clean prefix, writes a batch in order and publishes the new watermark only after the entire batch is durable. Readers always stop at the watermark. A new batch starts only after recovery finishes.

## Claims

The [model](../../lean/PrefixLog.lean) admits arbitrary element types and finite lists. A crash before publication can leave any prefix of the new batch on disk. A crash after publication preserves the entire batch. Every recovery attempt can trim any number of trailing uncommitted records, including none.

- `interrupted` proves that any finite sequence of attempts preserves the visible records. The remaining suffix length is its original length minus total trim capacity, floored at zero.
- `finish` and `idempotent` show that a complete recovery leaves exactly the visible prefix and repeating it preserves the same disk.
- `atomicAppend` combines both crash points with any recovery schedule. It recovers either the old prefix or the complete append according to the publication point.

For example, start at `[9]`, write `[4,5,6]` and lose power before publication. Trim one record and crash twice. The durable array is now `[9,4]`. Returning that array would expose 4. Correct reads and complete recovery both return `[9]`. The [control](../../lean/PrefixLogTests.lean) checks this difference and excludes a watermark ahead of durable data.

The [retry protocol](0052-log-retry.md) applies this recovery theorem to a client that can lose the publication reply.

## Reproduction and limits

Run `make check`. The [driver](../../tools/prefix_log.py) independently pops individual records and compares six ordered observations per schedule with Lean. It covers empty lists, repeated bytes, every write cut, publication, zero work, repeated crashes and excess recovery capacity. The 1,302 schedules include three old prefixes and four batches. Keep the `log.proof`, `log.cuts` and `log.controls` samples together. The first builds the model. The second runs the axiom audit and all traces. The last challenges the comparison with incorrect recovery observations. Run `make design` for the [Python regressions](../../tests/test_prefix_log.py).

This is a typed storage model. Atomic publication and ordered durability are premises. Torn records, stale snapshots, device flush behavior, multiple writers and eventual completion under unlimited crashes remain outside it. The local evidence store is a separate implementation. No replay or release decision depends on this experiment.
