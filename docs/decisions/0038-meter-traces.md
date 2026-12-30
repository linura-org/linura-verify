# 0038 · Check complete frame traces for the byte meter

The [embedded case study](../../ROADMAP.md#embedded-system-case-study) starts with E1. Choose one synchronous device interface for the [first arithmetic profile](../first-profile.md). Each input is a pair of bytes, tag then operand. Each reply is a success bit and the new balance. The device starts empty. Every frame is a distinct event, including consecutive equal frames.

## Interface specification

| Tag | Operand | Required behavior |
| --- | --- | --- |
| 0 | Zero | Reset to zero and report success, even immediately after a reset. |
| 1 | Any byte | Add to the balance, saturate at 255 and report success. |
| 2 | Any byte | Subtract from the balance, clamp at zero and report success. |
| 3 | Zero | Report success and the current balance. |
| Other pair | Including reserved operands on reset or read | Report failure and retain the balance. Continue with the next frame. |

## Claims and assumptions

[Meter.expected](../../lean/Meter.lean) specifies a reply in natural numbers. The implementation uses two M0 programs and bounded byte state. The generic simulation proof takes a one-step refinement and establishes exact reply traces from any byte state. The composition theorem discharges that refinement with two complete arithmetic claim records. The result requires normal termination, the exact reply sequence from initial state zero and one reply per frame for every finite input, including every prefix of repeated events.

[Restricted replay](../../lean/MeterReplay.lean) checks the original three-root packet before supplying the two positive terms to the composition theorem. The consumer fixes both programs and the contract. Swapping the two terms or substituting a device that loses reset must fail at the kernel. A separate theorem refutes the faulty device. Both results require the existing axiom policy. This is a new device specification, separate from the public R0 profile.

| Dependency | Assumption or remaining obligation |
| --- | --- |
| Input delivery | A host supplies complete ordered pairs, exactly once per event. The [stream receiver](0050-meter-stream.md) handles framing and partial delivery. Link retries and byte ordering remain host concerns. |
| State and output | Transitions are serial, atomic and uninterrupted. The host can deliver one reply before the next frame. Power loss and simultaneous interrupts need a platform model. |
| Progress | Finite trace evaluation terminates with enough resources. No real-time bound, scheduler fairness or hardware availability follows. |
| Implementation | The same pinned Lean kernel and M0 semantics are trusted. Rust execution is a differential check. E2 through E4 still require source, binary, loader, device and environmental evidence. |

## Reproduce

Run `make check`. Inspect the `e1.traces` and `e1.rust` measurements in the I1 sample. The [driver](../../tools/meter.py) runs the [Rust adapter](../../profiles/meter/device.rs) at optimization levels 0 and 3. It tests every arithmetic state and operand pair for each operation, every tag, malformed reads and resets, repeated inputs and a missing-reset variant. Compare every reply with an independent Python oracle. The first two frames credit one unit and then reset. The original replies with zero on reset. The faulty device reports one. Both use identical arithmetic functions.

The Rust corpus tests a finite implementation sample independently of the universal model theorem. No production device, privileged operation or deployment decision is involved.
