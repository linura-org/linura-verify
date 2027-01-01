# 0140 · Carry checked arithmetic into the byte meter

## Decision

[E1](0038-meter-traces.md) saturates a credit and floors a debit. The
[F6 private convention](0071-native-leaves.md) reports a low byte and a
status. At 255 plus 1 the low byte is zero with overflow. At zero minus 1
the low byte is 255 with underflow. Reading the low byte alone gets both
meter replies wrong. A subsequent reset hides either error in a final-state
comparison.

Use the [meter adapter](../../profiles/meter/device.rs), the two exact R0
units, their checked arithmetic operations, the two F5 parents and their
modeled F6 images. The [E2 theorem](../../lean/MeterTarget.lean) fixes the
adapter spelling and compares each adapted call with the original resolved
R0 function for any ready caller state. The proof uses the existing lowering,
image and caller-preservation results. The only successful translations of
faults are credit overflow to 255 and debit underflow to zero. Missing code
and crossed faults cannot produce successful replies.

Each arithmetic frame starts a fresh modeled call with current balance and
operand. The E1 simulation rule gives the exact reply sequence from every
initial byte and every finite complete frame sequence, including invalid
requests, reads and resets. The proof also gives one reply per frame from
zero. A separate per-use theorem applies the [relocated call guard](0095-relocated-leaf-use.md).
Lost premises withhold the result before status interpretation. The complete
trace theorem assumes ready calls. It does not assert availability.

## Replay and observations

The [restricted worker](../../lean/MeterTargetReplay.lean) checks a root
against seven submitted byte strings. The proof comes from the approved
source interpretation and lowering, independently of those files. Each of
the three sources, two parents and two images is substituted separately.
Every substitution must fail at the kernel without publishing a finding.
This includes a saved-register clobber with unchanged arithmetic replies.
The existing F6 controls and offline replay remain mandatory.

Run `make check`. Inside group 5 the [consumer](../../tools/meter_target.py)
uses the already compared positive F6 corpus before any images change.
The `e2.meter` duration is included in `f6.compare`. Do not sum those
durations. Every ordered pair is visited for both operations, including
32,640 faulting pairs each. Compare all 394,509 replies with the E1
expectations used by the existing group 7 Rust runs at optimization levels
zero and three. The measurement validator joins the exact input, device,
expected bytes, parents, images and checker. The groups run independently.

A short relocation trial expires each arithmetic call in turn and requires
the trace to stop at the corresponding site. [Focused regressions](../../tests/test_meter_target.py)
also exercise crossed status lanes, omitted pairs, a changed saved byte
and equal final balances after lost faults. Run them with
`python3 -IB -m unittest discover -s tests -p test_meter_target.py`.

## Limits

This advances E2 at L4, L8 and L9. The Rust adapter interpretation remains
trusted. R0 covers only its two arithmetic callees. The interpreter, private
calling convention, vector layout and external observations retain their
existing assumptions. No image bytes are executed as native code. There is
no rustc translation proof, final device binary, interrupt or physical I/O
model, E4 theorem or qualification change. The added restricted worker uses
only the existing checked and inventory outputs. The shared driver identity
changes. Follow the [local migration procedure](0010-local-trust.md#migration-and-evaluation)
for policy-bound evaluation.
