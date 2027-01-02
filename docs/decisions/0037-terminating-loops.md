# 0037 · Certify loop termination with a decreasing natural number

The [A track](../../ROADMAP.md#expansion-tracks) requires a loop invariant and a termination argument. [A7](../../lean/A7.lean) adds one mutable byte to a typed model. Its guard and body are [A6 flows](0026-guarded-returns.md). Each round checks the guard first. An untaken body cannot fault. An early return inside the body supplies the next byte. The outer loop returns its state at the first false guard.

## Obligations

The rule works over arbitrary state types, a precondition, invariant, postcondition and rank into natural numbers. Check each of these conditions independently.

| Obligation | Required result | Rejection case |
| --- | --- | --- |
| Initiation | Every admitted state satisfies the invariant. | Admit 241 when the invariant requires at most 240. |
| Preservation | A continuing round returns a state inside the invariant. | Raise the guard threshold to 241. |
| Descent | A continuing round strictly decreases the rank. | Subtract zero at state one. |
| Exit | Every normal stop in the invariant satisfies the postcondition. | Stop at 239 when the contract requires 240. |
| Safety | The guard and selected body are free of faults on the invariant. | Underflow inside the guard or overflow during an update. |

Induction on available updates proves normal termination for every budget at least the initial rank. At zero updates a final guard still runs. Insufficient fuel produces a separate missing result. A second theorem transports every run, including faults and insufficient fuel, through the F3 guard and body blocks. Loop control remains in the model.

For a byte, scanning all 256 states discharges the premises of the generic theorem. Before compiling the reviewed campaign, the A7 caller now checks a bounded
source-shape record for the two actual Rust bodies. It requires one `while`
guard in each body, the modeled conditional decrement in `drain`, the
increment in `fill`, and no unmodeled return or break. Removing a loop or
redirecting an update is rejected even if a replacement happens to preserve
the observed bytes. The shape record is included in the replay subject
identity. This is source correspondence for the reviewed loop subset, not a
general Rust parser or compiler theorem.

The [certificates](../../lean/A7Cases.lean) use kernel reduction. Draining by seven admits every byte and reaches zero. Filling by one admits 0 through 240 and reaches exactly 240. Its rank is 240 minus the current state. The exit proof does not extend to an initial state above 240.

## Reproduce

Run `make check`. The [corpus](../../lean/A7Corpus.lean) audits transitive axioms of the certificates and negative controls. The [driver](../../tools/a7.py) checks 1,024 examples against mathematical endpoints, each with the source model, lowered blocks and debug and optimized [Rust loops](../../profiles/a7/lib.rs). The two extra settings, stride 13 and limit 255, test reuse. States above the admitted fill limit are differential observations only. Python diagnostics exercise separate witnesses and cannot prove a loop.

This tests reviewed Rust fixtures with positive strides. No arbitrary Rust loop extraction, mutable aliasing, general assignment, nested control, target-level loop compilation or execution-time guarantee is implied. The model definitions, checker, compiler, host and fixture translation remain trusted. A6 extraction and public R0 replay remain unchanged.
