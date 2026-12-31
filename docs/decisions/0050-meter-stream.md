# 0050 · Deliver the E1 byte meter in arbitrary chunks

## Decision

Keep [the original meter](0038-meter-traces.md) responsible for complete two-byte frames. Put one receiver in front of it. A caller may split bytes anywhere, send empty chunks or supply several frames together. Only the concatenated byte sequence determines the replies and the pending input.

The receiver starts with a zero balance and no pending tag. A first byte becomes the pending tag. Only a second byte completes the frame and triggers a reply. This applies to every tag, including zero and reserved tags. An invalid pair reports failure, preserves the balance and consumes both bytes. Repeated pairs remain separate calls.

| Input chunk in order | New replies as (success, balance) | Pending tag |
| --- | --- | --- |
| `[1, 150, 1]` | (true, 150) | 1 |
| `[]` | None | 1 |
| `[150, 0]` | (true, 255) | 0 |
| `[1, 0]` | (false, 255) | 0 |
| `[0, 3, 0, 255]` | (true, 0), (true, 0) | 255 |

A temporary boundary retains the outstanding tag. Ending the stream here reports an incomplete frame with tag 255. No additional reply or state change occurs. A clean end requires no pending tag. The [Rust receiver](../../profiles/meter/stream.rs) consumes itself on `finish` and returns either `Ok(())` or `Err(tag)`. To resume a partial frame, keep the receiver live and call `feed` again. A new receiver always starts a separate stream.

## Proof and replay

[MeterStream](../../lean/MeterStream.lean) separates the mathematical pairing of the full byte string from the receiver that processes one byte at a time. The Lean state records the reply history in reverse for observation. The Rust adapter emits replies through a synchronous callback.

| Result | Scope |
| --- | --- |
| `reconstruct`, `splitWire`, `byteCount` | Every finite byte string corresponds exactly to a sequence of complete frames and at most one trailing tag. Re-encoding recovers every byte. |
| `independent`, `resume` | For any device and starting state, rechunking preserves the entire result, including the balance, pending byte, replies and any fault. Processing a suffix continues from the exact previous state. |
| `awaitOperand`, `traceExact` | An unmatched tag leaves the balance and replies unchanged. For any starting balance and accumulated replies, the receiver extends the history by the original frame trace and reports the exact residual tag, or propagates the device fault. |
| `compose` | The existing complete-frame theorem implies the stream contract from the empty state. There is one reply per complete frame. The final balance equals the most recently reported balance or zero when no reply was emitted. |

[Restricted replay](../../lean/MeterReplay.lean) rechecks the original M0 terms and uses the same composed meter proof to establish `Replay.stream`. The two existing device roots and their negative controls remain required. A receiver that drops a pending tag at each boundary must fail substitution at the kernel. Two distinct refutations are checked. `Replay.lostTag` witnesses incorrect final accounting on `[[0]]`. `Replay.splitFrame` witnesses changed results on `[[1], [], [7]]` compared with `[[1, 7]]`. Every root is subject to the existing transitive axiom allowance.

## Reproduce

Run `make design` for the [offline regressions](../../tests/test_meter_stream.py). Run `make check` with the pinned tools for proof replay and the [chunked Rust comparison](../../tools/meter_stream.py). The `e1.traces` phase checks all five roots. The `e1.rust` phase still checks 394,509 complete frames. The `e1.stream` phase compares 1,801 streams with 12,850 chunks under optimization levels 0 and 3. Both Rust phases use the same device and arithmetic sources.

The corpus covers all 1,024 partitions of an eleven-byte sequence with a repeated credit, invalid reset, real reset, read and unmatched zero. Other cases include every trailing tag, split commands, empty chunks, empty streams, arithmetic limits and long sequences delivered at six widths. The Python oracle pairs the concatenation once and uses [the frame simulator](../../tools/meter.py) to compute all replies. It compares each prefix's newly emitted replies, pending tag and final status. A separate oracle drops each chunk's odd tail to check the faulty Rust variant. The [test driver](../../profiles/meter/chunks.rs) uses length-prefixed chunks and explicit observation markers only in the build harness.

## Remaining assumptions

The byte stream must arrive in order, exactly once, with a known initial frame boundary. No recovery from lost or reordered bytes is claimed. Processing is serial and uninterrupted, the callback must return normally and resources must suffice. There is no hardware, timing, power-loss, interrupt, source correspondence, firmware or deployment guarantee. E2–E4 remain open. The public replay rules are unchanged. Registering build inputs changes the pinned checker identity, so follow the [migration procedure](0010-local-trust.md#migration-and-evaluation) for policy-bound use.
