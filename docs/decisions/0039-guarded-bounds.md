# 0039 · Check cumulative and peak bounds for guarded returns

An [A6](0026-guarded-returns.md) guard can bypass an expensive call or prevent a fault. A helper's early return must still resume its caller. D3 checks these paths on the linked [F3 blocks](0021-scalar-lowering.md) for a complete guarded module.

## Guarantee

The [D3 theorem](../../lean/D3.lean) starts at the decoded A6 table. Each export retains its ordered signature and its own return scope. The four bounds refer to the same linked function and cover every typed input, including a failed initializer, guard or selected result.

| Bound | What the theorem checks |
| --- | --- |
| [D1 work](0027-f3-resources.md) | The executed instruction count through return or first fault. |
| D1 frames | Cumulative logical slots and activations allocated during execution. |
| [D2 operands](0033-peak-storage.md) | Every live operand sample, including suspended caller operands and packed arguments. |
| D2 live frames | Every live frame sample, including the entry activation, parameters, locals and suspended frames. |

Each meter returns exactly the result of the guarded evaluator. The static bounds consider both arms independently for each metric. They can exceed the cost on any particular input. `D3.lazyGuard` also proves a property of the actual execution. Given the same guard and input frame, changing the unselected path preserves every cumulative charge, result and live-storage sample. If the test faults, both paths may change. The static bounds and the rendered image may still differ.

In the [Lean tests](../../lean/D3Tests.lean), an early return skips two successive calls. Each call checks a byte increment and stores the result in a local. On input 255 the early return uses three work units, allocates no frame slots and reaches peaks of one operand and three frame slots. Taking the other path on input zero uses 19 work units, allocates six slots and reaches peaks of two operand and six frame slots. On input 255 the first call overflows after nine work units. On 254 the second overflows after 17. A separate failing test checks that an underflow in the guard preempts an overflowing return.

## Replay

Run [the offline build](../../CONTRIBUTING.md#local-checks) with `make check`. Compare the subject and image on the `A6 guarded returns` and `D3 resources` lines. The [A6 corpus](../../lean/A6Corpus.lean) writes `guarded.f3` from the exact linked functions it compares with guarded evaluation. The existing Rust comparison checks the same reviewed input domains. For the [fixture](../../profiles/a6/lib.rs), `linked` has upper bounds of 27 work units, six cumulative frame units, three live operand slots and six live frame slots.

The [driver](../../tools/d3.py) reuses the D1 and D2 image scans. It submits a canonical object containing the A6 program and one pair of cumulative and peak pairs per export. The [restricted worker](../../lean/D3Replay.lean) uses the consumer's independently staged table and image for its goal. The kernel checks the A6 proof, the equality of both computed artifacts with the proposed image and bounds, and the guarded resource theorem. Only the existing transitive axiom allowance applies.

Two controls distinguish program identity from numerical agreement.

- Replace the early return in `clamp` with a final conditional. The F3 image and bounds remain identical. The requested A6 table must still match.
- Reverse the loads used by the guard in the image. All four bounds remain identical. On arguments 7 and 3 the new comparison returns 7 instead of 3. The exact F3 rendering must still match.

The worker also rejects an incomplete table, understated work or live frame bounds, noncanonical data and a source proof alone. The `d3.controls` and `d3.replay` measurements must refer to the same checker and A6 workload. These measurements describe replay overhead.

## Boundary

The front end, guard segmentation, codecs, staged inputs, driver, Lean installation, kernel and host remain trusted. The candidate scans cover the current A6 extraction grammar, where locals precede the guards. The general theorems use typed flows. This experiment supplies no general Rust correspondence proof, native memory or deadline guarantee, public evidence profile or release authority.
