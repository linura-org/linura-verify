# 0045 · Encode F4 register programs as canonical binary images

The [register proof](0036-register-machine.md) binds a rendered instruction list. Extend it to the exact bytes of one self-contained image. A certificate for the text alone leaves open which instruction a binary reader executes, how it interprets a branch displacement and where the image ends.

## F5/v1

Start with the three bytes `46 34 01` in hexadecimal (ASCII F4 and version one), then a little-endian unsigned 16-bit instruction count. Admit 1 through 65,535 instructions. The rest of the frame contains exactly that many four-byte words. The only return is the last instruction. A branch offset counts words to skip after advancing one instruction. Its target must remain in the image. Validate every word, including skipped paths.

| Tag | Operation | Register byte | Last two bytes |
| --- | --- | --- | --- |
| 0 | Immediate | Destination | Byte value followed by zero |
| 1, 2, 3 | Move, add, subtract | Destination and source | Zero |
| 4, 5 | Overflow trap, underflow trap | Zero | Zero |
| 6 | Branch if less than or equal | Left and right | Little-endian unsigned offset |
| 7 | Jump | Zero | Little-endian unsigned offset |
| 8 | Return | Source | Zero |

The first register occupies the low nibble. A second register uses the upper nibble. All unused bits must be zero. There is no alignment padding. Forward branches, explicit trap flags and register contents retain their F4 meaning.

## Checked link

The [Lean codec](../../lean/F5.lean) encodes only valid layouts. Its decoder consumes the count exactly and checks the candidate's encoding against all input bytes. This rejects noncanonical padding, alternate headers and malformed layouts without a second set of validation rules.

- `roundtrip` recovers the original instructions from any successful encoding. The proof covers register packing, 16-bit reconstruction and ordered decoding with a partial accumulator.
- `canonical` proves that every accepted frame re-encodes exactly. `exactImage` binds an image of length `5 + 4 × count`, unique bytes and equal execution for every pair of byte inputs.
- `noFallthrough` proves that execution of an accepted image returns a value or a fault. An in-range instruction pointer stays in range until a return or trap. This also covers programs outside the source examples.
- `certify` requires the existing F4 chain, including its register capacity check, and a fresh equality between the encoded assembly and the staged bytes. It preserves the original source behavior, including the empty event trace.

## Replay and limits

During `make check`, the [driver](../../tools/f5.py) encodes the F4 text produced by the offline suite. The [restricted worker](../../lean/F5Replay.lean) rereads the source packet, F1 and F4 artifacts and binary file per A1 entry. It checks the composed theorem against literal bytes and compares the decoded rendering with the actual F4 text. All entries must pass the existing transitive axiom audit. The original F4 proof alone must fail at the binary goal.

Set a reserved byte in the return word and require decoder rejection. Change the overflow trap to underflow in the guarded credit program and keep the original text. The guard hides the change from result comparisons. The new image decodes but the kernel rejects its binding. Both failures must leave empty outputs. [Lean tests](../../lean/F5Tests.lean) and [producer tests](../../tests/test_f5.py) exercise the largest count, the longest legal jump, unreachable words, arithmetic faults and malformed frames. The diagnostic phases `f5.encode`, `f5.controls` and `f5.replay` bind the same binary set to the F4 packet, checker, stack and machine identities.

The worker handles reviewed offline entries within existing resource limits. A representable size does not promise that a complete source proof of that size fits the worker. The Lean semantics, kernel, file reading and quotation of bytes, reviewed driver and host remain assumptions. The Python encoder cannot authorize a result. F5 defines a format for this abstract machine only. Vendor instruction sets, linking, relocation, executable loading, hardware behavior and release qualification remain open.
