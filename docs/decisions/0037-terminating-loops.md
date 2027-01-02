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

For a byte, scanning all 256 states discharges the premises of the generic theorem. The [certificates](../../lean/A7Cases.lean) use kernel reduction. Draining by seven admits every byte and reaches zero. Filling by one admits 0 through 240 and reaches exactly 240. Its rank is 240 minus the current state. The exit proof does not extend to an initial state above 240.

## Reproduce

Run `make check`. The [corpus](../../lean/A7Corpus.lean) audits transitive axioms of the certificates and negative controls. The [driver](../../tools/a7.py) checks 1,024 examples against mathematical endpoints, each with the source model, lowered blocks and debug and optimized [Rust loops](../../profiles/a7/lib.rs). The two extra settings, stride 13 and limit 255, test reuse. States above the admitted fill limit are differential observations only. Python diagnostics exercise separate witnesses and cannot prove a loop.

This tests reviewed Rust fixtures with positive strides. No arbitrary Rust loop extraction, mutable aliasing, general assignment, nested control, target-level loop compilation or execution-time guarantee is implied. The model definitions, checker, compiler, host and fixture translation remain trusted. A6 extraction and public R0 replay remain unchanged.

## Later source correspondence experiment

The original campaign checks endpoints. Replacing the decrement by
one when `x > stride` still drains every byte to zero. The same final
bytes therefore cannot establish which loop ran.

The [A7 driver](../../tools/a7.py) now checks the full two-function
grammar before the loop campaign. Consume all tokens, including the
positive-stride assertion, comparisons, updates, return values and
item boundaries. Keep the driver and parameter order fixed. A second
loop, extra statement, changed operand or text hidden inside a comment
cannot satisfy a required operation.

The [Lean consumer](../../lean/A7Corpus.lean) interprets the projected
guard, decrement and increment. For an accepted projection it proves
equality to the existing model at every byte parameter and inherits
the certificates for stride seven and limit 240. It rejects each
single-operand control. The Rust worker runs the unit decrement as a
negative control at both optimization levels and requires it to match
all endpoints. Both I1 rows bind the exact source, reviewed driver,
projection, controls, checker and parent identity.

Run `python3 -IB tests/test_a7.py` and `make check`. The grammar,
tokenization and translation from Rust into projection fields remain
trusted. The result adds no general loop extraction, compiler
correspondence or public replay authority.
