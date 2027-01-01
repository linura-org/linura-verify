# 0052 · Retry an append after losing its reply

> **Current cross-reference.** E6 retains a request position across retries. [E7](0074-replicated-retries.md) applies that discipline at multiple replicas under a single writer.

A client that loses a reply cannot tell whether its append reached durable storage. [Prefix recovery](0047-prefix-recovery.md) gives an exact committed list after every restart. Use the next slot number as the request identity for one writer. Store one complete payload per slot, including empty payloads. A client must retain its chosen slot and exact bytes across retries.

| Condition | Result | Change |
| --- | --- | --- |
| Next slot, crash before publication | Pending | Recovery discards any staged record |
| Next slot, publication completed | Stored | One new committed slot |
| Earlier slot with identical payload | Duplicate | None |
| Earlier slot with different payload | Conflict | None |
| Slot beyond the end | Gap | None |

The [model](../../lean/LogRetry.lean) checks the stored payload even when later slots have been filled. For every finite history of attempts on the same next slot, `once` proves that recovery returns the old log plus one entry if any publication completed, or the unchanged log otherwise. `replay` distinguishes a retry from an attempt to reuse a slot for different data. Equal payloads in different slots represent separate requests.

## Reproduce

Run `make check`. The [driver](../../tools/log_retry.py) compares a map of published positions with the linked recovery model after every attempt. Keep the `retry.attempts` and `retry.controls` samples. The corpus contains 810 three-attempt schedules, including publication after staging, interrupted recovery and a retry after publication. A deliberately blind writer duplicates a record. The [Lean controls](../../lean/LogRetryTests.lean) refute that result and reject a changed payload. The [Python tests](../../tests/test_log_retry.py) also run in `make design`.

The model assumes a single writer, persistent monotone slots, intact records, ordered durable writes and an atomic watermark. Lost replies are represented by another attempt at the same slot. A pending result describes the model state and does not imply a client received a reply. This exercise cannot prove message delivery, eventual completion, safety under rollback of committed state or correctness of a filesystem. It never writes to the evidence store.
