# 0036 · Lower F1 stack programs to a flat register machine

The [F1 proof](0017-checked-lowering.md) ends at a structured byte program. F4 extends that chain by one pass. Its [machine](../../lean/F4.lean) has sixteen byte registers, a flag and a forward instruction pointer. This small instruction set belongs to this experiment. It lets us check register reuse, branch offsets and fault placement independently of a hardware target.

## Machine contract

Execution starts at instruction zero with the first argument in register 0, the second in register 1 and the flag clear. The test convention initializes the other registers with the second argument. The general assembly proof allows arbitrary unrelated register contents and an arbitrary initial flag.

| Instruction | Effect |
| --- | --- |
| `imm d v`, `mov d s` | Write the literal byte or source register to the destination. Preserve the flag. |
| `add d s` | Store the low byte of the sum in the destination. Set the flag exactly when the sum exceeds 255. |
| `sub d s` | Subtract the source from the destination, clamping at zero. Set the flag exactly on borrow. |
| `trap.overflow`, `trap.underflow` | If the flag is set, stop with the named fault. Otherwise continue. |
| `ble a b k`, `jump k` | Skip the next `k` instructions when the unsigned comparison holds, or unconditionally for a jump. |
| `ret r` | Stop with the byte in the selected register. |

Offsets are natural numbers measured in instructions. No instruction jumps backward. Execution terminates by structural recursion over the remaining list. Falling off the end has no result. Every block covered by the theorem returns a byte or its first arithmetic fault, with an empty event trace.

## Simulation

`F4.lower` checks the maximum number of simultaneously required register positions across both arms, every initializer and the final result. Programs requiring a seventeenth register are unsupported. Register numbers in the raw assembler are reduced modulo sixteen. Only the capacity-checked path is covered. [Tests](../../lean/F4Tests.lean) exercise the exact capacity boundary.

Locals occupy the low registers. A live F1 operand at depth zero follows the last local. A push writes the next free register, a binary operation reuses its left input and a store keeps the initializer's result as the new last local. The register file needs no separate stack pointer. Checked operations emit an arithmetic instruction followed by its trap. Wrapping addition omits the trap. An F1 branch emits a conditional skip over the first arm and its jump, then skips the second arm on return from the first. Both paths reuse the registers of the consumed comparison operands.

`F4.emit_correct` handles every typed F1 instruction under the register bound and any continuation respecting the representation of the locals and live stack. It proves that a fault bypasses that continuation. `F4.assemble_correct` extends the simulation to complete blocks. `F4.preserves` states the observation equivalence for all byte pairs, outcomes and traces.

## Replay and controls

Run [the offline build](../../CONTRIBUTING.md#local-checks) with `make check`. Compare the A1 packet identity and F1 images with the `F4 lowering` report. The [restricted worker](../../lean/F4Replay.lean) checks the original A1 terms and source units again. The [composed theorem](../../lean/F4Artifact.lean) requires the exact F1 rendering, the register limit and the exact F4 rendering. It carries the original source specification through both passes. Omitting the final equality must fail. The transitive axiom audit allows only the existing `propext` exception.

The [driver](../../tools/f4.py) records `f4.lower`, `f4.controls` and `f4.replay` in the offline benchmark. It checks every ordered byte pair per A1 entry against the prior Rust-checked corpus. A separate Python reader interprets each flat text image with a numeric instruction pointer. Compare its results with the [Lean interpreter](../../lean/F4Corpus.lean) over the same inputs and two additional programs.

- Hoist a checked addition before the saturation guard. At (254, 2) F1 returns 255 and the modified machine overflows. A checked witness refutes preservation. Replay also rejects the modified text against the original proof.
- Evaluate a subtraction before an addition even when its result is unused. At (254, 255) the first fault is underflow. At (255, 254) the subtraction succeeds and addition overflows.

Additional controls change the F1 addition to wrapping or change the F4 overflow trap to an underflow trap. The saturation guard hides those differences from value comparisons. Both changes must fail exact artifact binding.

## Scope

The proof concerns the typed instruction list rendered as `F4/v1` text. The Python decoder and emulator provide separate test evidence. The source interpretation, renderer, Lean installation, kernel, host and reviewed driver remain trusted. Calls, spilling, a physical instruction encoding, linking, relocation, loading, platform faults, native resources and hardware execution remain open. No benchmark or report confers release authority.
