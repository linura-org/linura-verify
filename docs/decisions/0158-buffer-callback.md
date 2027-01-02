# 0158 · Check a synchronous foreign guard before a buffer push

## Decision

Extend the [B6 interface](0078-buffer-abi.md) with a separate B7 symbol, `linura_verify_guarded_v1(Frame, Byte, Guard)`. Keep `linura_verify_buffer_v1` unchanged. The new operation uses its Rust implementation for canonical reads and pushes. The [C callback](../../profiles/buffer_abi/caller.c) itself calls the old symbol, so the boundary is crossed in both directions. The original reply alone cannot detect two calls or a leak of spare bytes.

The [Rust provider](../../profiles/buffer_abi/contract.rs) accepts a by-value frame, operand and nullable C function pointer. The callback takes a frame and an operand by value and returns a byte. Use the same alignment, field offsets and reply encoding as the existing interface. Check conditions in order.

| Input | Calls | Status | Value | Returned frame |
| --- | ---: | ---: | --- | --- |
| Length above two | 0 | 4 | Zero | All zeros |
| Full frame | 0 | 3 | Operand | Original frame |
| No callback | 0 | 6 | Operand | Original prefix |
| Callback returns nonzero | 1 | 7 | Operand | Original prefix |
| Callback returns zero | 1 | 2 | Zero | Original prefix with operand appended |

Every unused slot in a returned or offered frame is zero. On an eligible frame, offer the canonical prefix before any push. The closed callback reads slot zero of the offered copy through the old symbol. It returns the first byte if present, otherwise the operand. The read cannot trigger another callback. Normal dispatch therefore has at most one callback and one nested foreign read per request.

## Checks

The [Lean model](../../lean/BufferCallback.lean) treats the callback as an arbitrary total function of a copy and the operand. It proves equality to a direct field and event contract, the exact call budget, independence of spare bytes and the nested policy's result. The [driver](../../lean/BufferAbiTests.lean) audits assumptions under the existing propositional extensionality allowance. This models synchronous observations only. It cannot certify arbitrary callback side effects.

Run `make check` with the [pinned tools](../engineering.md#dependency-inventory). The [ABI campaign](../../tools/buffer_abi.py) reuses the A15 checked [buffer map](../../tools/buffer_source_map.py) and binds the reviewed Rust adapter, export and C driver together before compiling. Changes to the closed pair require rechecking both declarations and updating their identities. Run both interfaces in the same linked binaries on Linux x86-64 GNU at levels 0 and 3. Compare every field against an independent byte-prefix oracle. The existing 4,352 calls precede 2,560 guarded calls with 770 nested reads, including every byte decision.

Each guarded row echoes five input bytes and a five-byte reply, followed by the callback count, three-byte offer, operand, five-byte nested reply and decision. The count saturates at three to prevent wraparound. Zero out the event fields for a skipped callback. Require a complete 21-byte row per input. The original I1 phases bind both corpora, source map, transcripts and control witnesses.

| Injected fault | Changed guarded rows | First zero-based row |
| --- | ---: | ---: |
| Duplicate the callback | 770 | 1 |
| Offer unsanitized fields | 768 | 1 |
| Refuse only decision one | 510 | 1 |
| Drop the full buffer rejection byte in the original provider | 512 | 6 |

The first two faults preserve every outer reply. The original swapped-argument control affects only the direct C calls. Check the original layout reversal and a mismatched callback return type with syntax-only Clang diagnostics. Never link an incompatible declaration. The [regressions](../../tests/test_buffer_abi.py) also reject stale mappings, malformed streams, missing observations and incorrect diagnostic classes.

## Limits

Trust the reviewed sources and mapping implementation, compatible C and Rust function pointer representations on this target, symbol uniqueness, compilers, linker, loader, runtime and instrumentation. The C observer uses single-threaded state. Only the local zero or reviewed live function pointer may be passed. It is never retained. Assume normal return, no unwinding across the boundary and no asynchronous or concurrent invocation. No data pointer, borrow or allocation crosses the boundary. The source mapping covers the underlying fixed buffer. The adapter and linked calls remain finite observations. Independent reproduction, loaded code identity, full C and Rust correspondence and general callback safety remain open.

This diagnostic grants no R0 authority or release qualification. Keep Q05 subject changes and Q09 empirical evidence separate from proof. Reassess checker identity under the [existing migration rules](0010-local-trust.md#migration-and-evaluation).
