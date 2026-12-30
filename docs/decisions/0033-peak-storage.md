# 0033 · Bound live operand and frame storage across F3 calls

[D1](0027-f3-resources.md) charges each logical allocation. To size a stack we also need to know what stays live while a callee runs and what a return releases. D2 checks two independent upper bounds for every export in the [linked F3 image](0021-scalar-lowering.md).

## Units and lifetimes

The [D2 model](../../lean/D2.lean) observes storage at entry to each typed instruction and on each successful exit. Composite instructions include the observations of their executed children. F3 operations are atomic between these boundaries.

| Resource | Occupancy at one boundary |
| --- | --- |
| Operand slots | One per scalar, including unit. A packed argument cell occupies one marker plus one slot per argument already packed. Add suspended operand tails. |
| Frame slots | One activation plus all parameters and in-scope locals per active or suspended frame. Include the entry frame. |

Pairing moves a scalar into the pack. Calling removes the pack, transfers the parameters to a fresh frame and starts the callee on an empty operand stack. Each of its samples includes the caller's entire frame and the operands underneath the removed pack. Returning releases the callee and pushes one result. A store transfers a scalar into a local for its body. The next instruction sees the current shape, so a released temporary contributes nothing to later samples.

A branch consumes its condition before running one arm. The first fault ends the trace without a successful exit or continuation. The static bound covers both arms and both parts of a sequence by taking maxima. It adds suspended occupancy to each callee bound. The two peaks need not coincide or be attainable.

## Proof and examples

`D2.sound` proves that for every typed instruction, starting frame and operand stack, the trace returns exactly the F3 result or first fault and every sample is within the structural bound. The [Lean tests](../../lean/D2Tests.lean) retain a pending addend in each of five suspended callers. Including the leaf gives seven operand slots and twelve frame slots even when the leaf overflows. Two sequential calls to a child with one local cost four cumulative frame allocations in D1. Only three frame slots are simultaneously live, including the parent activation.

For the [reviewed scalar fixture](../../profiles/a5/lib.rs), `advance` peaks at three operand slots while packing two arguments. Its second call to `below` keeps five caller frame slots and adds three callee slots. In `minimum` the five arguments to `choose` plus their marker require six operand slots. The caller activation and the callee's six frame slots require seven frame slots.

## Reproduction and limits

Run [the offline build](../../CONTRIBUTING.md#local-checks) with `make check`. Compare the subject and image on the `D2 resources`, `D1 resources` and `F3 lowering` lines. The [candidate calculation](../../tools/d2.py) scans both arms from the same operand depth and reuses earlier callee bounds. It targets the A5 rendering where stores extend the remaining top-level body. Only [the restricted consumer](../../lean/D2Replay.lean) can establish the D2 theorem. It fixes the claim and constructor before the [shared replay code](../../lean/ResourceReplay.lean) reads the candidate. Kernel replay checks the source, complete image and canonical ordered table of operand and frame peaks. It also checks the transitive axiom inventory and rejects a lowering proof alone.

Controls reject incomplete, altered or noncanonical tables, a different cumulative table and an image that swaps addition with subtraction while preserving both bounds. The [benchmark](0013-replay-measurements.md) links `d2.controls` and `d2.replay` to a separate checker identity and checks the same export count, subject and image. Changes to the shared replay code also change the D1 checker identity.

The trust assumptions of D1 remain. The model omits native layout, register allocation, spills, arithmetic scratch space and the host cost of constructing traces. A native stack or memory guarantee needs a checked correspondence to a target with its own calling convention. These diagnostics give no deadline, worker quota or release approval.
