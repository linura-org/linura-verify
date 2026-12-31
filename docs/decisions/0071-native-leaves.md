# 0071 · Bind arithmetic leaves to x86-64 bytes and a return convention

A checked add on 6 and 2 returns 8. The caller also keeps 37 in BL. Replacing a scratch write with a write to BL leaves the arithmetic intact but returns with BL equal to zero. A caller that relies only on the arithmetic theorem will miss the violation.

## Boundary and inputs

The input family is the [F1](0017-checked-lowering.md) block that loads argument slots 0 and 1, performs one checked addition, checked subtraction or wrapping addition, and returns. Its wrapping member is the existing `F1.wrapping`. [F4](0036-register-machine.md) assigns the two loads to registers 2 and 3. Checked arithmetic immediately tests the appropriate fault. [F5](0045-binary-images.md) encodes the register program. F6 takes this exact F5 image and the corresponding candidate x86-64 bytes as the pair to check. These three leaves have their own subjects. There is no native translation claim for the other F4 programs or the A1 package.

The [machine](../../lean/F6.lean) covers a register-only body followed by one near return. The [driver](../../tools/f6.py) proposes concrete encodings for the supported F4 shapes. The restricted worker bounds each input file at 32 bytes, checks both decoders and binds the actual byte lists to the proof goal. The only consumers of the native fragment are interpreters. No executable mapping, native call or external code input is involved.

## F6/x86-64/byte-pair/v1

This experimental convention takes unsigned operands in DIL and SIL. It returns the result in AL and a status in DL. Zero indicates success, one indicates addition overflow and two indicates subtraction underflow. The raw AL byte wraps on either arithmetic fault. The logical result of a fault omits that byte. The remaining status values are invalid. No hardware exception implements these checked faults.

| Encoding in hexadecimal | Operation | Modeled effect |
| --- | --- | --- |
| `40 88 f8`, `40 88 f1` | `mov al,dil`, `mov cl,sil` | Copy the argument bytes. The REX prefix selects DIL and SIL. |
| `00 c8`, `28 c8` | `add al,cl`, `sub al,cl` | Write the low eight bits and set CF on unsigned carry or borrow. |
| `0f 92 c2` | `setb dl` | Copy CF into the status byte. |
| `00 d2` | `add dl,dl` | Double DL to distinguish a subtraction fault. |
| `b2 00` | `mov dl,0` | Wrapping addition always succeeds. |
| `b1 00`, `b3 00` | `mov cl,0`, `mov bl,0` | Clear a scratch byte or, in the adverse image, a preserved byte. |
| `c3` | `ret` | Resume at the entry stack word and advance RSP by eight. |

AL, CL and DL are volatile. The convention preserves the rest of each of their registers, all of RBX, both argument registers, RBP and R8 through R15. The model tracks CF where read and leaves flags unconstrained at return. It consumes instruction bytes in order, so RIP denotes entry and return locations. There are no branches, data writes or other memory reads. The immutable return word represents the top of the stack.

Assume 64-bit mode, a readable stack word, valid code and return addresses, adequate resources, no asynchronous interference and ordinary near-return behavior. `Ready` requires eight-byte entry stack alignment and bounds the stack increment and code extent in the 64-bit address space. Address translation, protection faults, return instrumentation and stack provisioning are outside the model. This custom convention provides no platform ABI compatibility claim.

## Proof and falsification

The [bridge](../../lean/F6Bridge.lean) uses `F4.preserves` and `F5.exactImage` to connect each input image to its F1 result. The machine proof covers arbitrary argument bytes, initial CF, scratch values and saved state. `certify` requires both encoding equalities and proves that every ready call decodes, returns the specified result or fault and preserves the caller state. The proof uses the actual byte decoder. Its round trip covers every list of supported instructions. The lowering guarantee covers only the three named block shapes.

The [isolated replay](../../lean/F6Replay.lean) constructs the proof separately from the literal bytes read for the goal. The kernel checks the resulting proposition and transitive axiom allowance of `propext`. A stale theorem fails when a parent or target changes. That failure alone cannot identify a semantic violation. `refute` checks the changed bytes afresh. It establishes arithmetic agreement on the entire domain, exhibits the saved-byte change for the ready call above and proves the full calling contract false. This distinction keeps Q05 invalidation separate from a checked counterexample.

## Reproduce

Run `make check` with the [pinned tools](../../CONTRIBUTING.md#local-checks). Keep the `F6 leaves` record with the tested revision. The benchmark binds all three phases to the same checker, convention, parent images, original and substituted bytes.

- `f6.replay` checks the original three roots. Every report names both byte lists, its finding, the sample AL, DL and BL and the audited axioms.
- `f6.compare` compares the [Lean interpreter](../../lean/F6Corpus.lean) with independent Python decoding, byte arithmetic and F4 execution for all 65,536 ordered pairs per operation. The corpus uses nonzero initial scratch bytes, BL equal to 37 and initial CF set.
- `f6.controls` changes the last parent, appends an extra return, then substitutes the valid saved-register write. Each stale or malformed replay must fail for the expected reason with no partial output. The new counterexamples and second 196,608-case comparison must preserve AL and DL while changing BL.

The [regressions](../../tests/test_f6.py) include truncated fragments, operand substitutions, wrap and borrow boundaries, stale inventories and a caller whose BL already equals zero. The latter illustrates why agreement on one caller can hide a clobber. Trust the encoding table, modeled instruction effects, quoted inputs, Lean kernel, reviewed checkout and host. No object-file, relocation, loader, hardware or release guarantee follows.
