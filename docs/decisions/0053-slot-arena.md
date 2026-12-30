# 0053 · Check an F3 slot arena against a byte budget

[D2](0033-peak-storage.md) bounds live operand and frame slots across a complete call chain. Those counts alone do not place a byte in memory. D4 chooses one explicit layout, reserves the two regions independently and checks their offsets at every D2 observation.

## Consumer policy

The [model](../../lean/D4.lean) names the layout `F3/slot16-u32/v1`. Its offsets start at zero. Every scalar, argument marker and activation gets one 16-byte slot. The payload space accommodates the widest A5 scalar, a 128-bit integer. The typed instruction shapes supply the roles. The model reserves no additional bytes for dynamic tags. It assumes a separately supplied, 16-byte-aligned base and uses only relative offsets.

For operand peak O and frame peak F, assign operand i slot i and frame j slot O + j. Slot k occupies the half-open interval from 16k to 16(k + 1). The frame region starts at 16O and the arena ends at 16(O + F). A region with fewer live values keeps its full reservation. The peaks can occur at different instructions or on different paths. Each entry uses one arena for an invocation including all its suspended callers and callees within that invocation. Independent invocations do not share an arena.

The checked replay fixes a budget of **208 bytes** per entry. It fits the largest reservation in the [reviewed A5 fixture](../../profiles/a5/lib.rs) exactly. This choice exercises equality at the boundary. It gives no evidence that a particular host has this much usable storage.

| Entry | Operand slots | Frame slots | Frame start | Arena bytes |
| --- | ---: | ---: | ---: | ---: |
| `advance` | 3 | 8 | 48 | 176 |
| `minimum` | 6 | 7 | 96 | 208 |
| Twelve-argument control | 1 | 13 | 16 | 224 |

## Proof and refusals

`reserveExact` characterizes successful reservation for any natural-number budget and pair of peaks. Reject a zero budget or zero region first. Reject an unrepresentable budget or exclusive end next. Even the one-past offset must fit in 32 bits, so 268,435,455 slots fit and one more overflows. Finally reject an end beyond budget. Lean uses unbounded arithmetic for these checks. The [Python proposal](../../tools/d4.py) instead divides the remaining address space by the stride before multiplying.

`ordered` separates every pair of ordered slots. `separated` puts every operand before every frame. `sound` applies D2 to the linked block and lifts each actual live index to a nonempty aligned interval in its assigned region. The complete interval fits the offset limit and both regions fit the budget. The trace returns exactly the F3 result or first fault. `certify` ties the bounds and offsets for every export to a single A5 compilation and exact F3 image.

## Replay

Run `make check` with the [pinned tools](../../CONTRIBUTING.md#local-checks). Compare the subject, image and entry order on the D2 and D4 resource lines. The D4 parent must be the D2 checker. The [restricted consumer](../../lean/D4Replay.lean) decodes a canonical pair. Its first component holds the model name and budget. Its second contains the ordered peak pairs and ordered byte pairs. The consumer reconstructs the A5, F3 and D2 proofs before checking the fixed policy, exact layout and budget obligation. A D2 certificate alone cannot discharge D4. The kernel checks the transitive axiom inventory with the existing allowance of `propext`.

- `d4.controls` rejects a different model, larger budget, missing layout, shortened region, swapped peaks with the same total byte count, noncanonical packet and changed arithmetic with equal peaks. A separate twelve-argument program passes D2. Its correct 224-byte layout must fail D4. Restore the original source and image before positive replay.
- `d4.replay` checks the entire reviewed fixture. The benchmark links both phases to D2 while retaining the distinct D4 checker, model and budget. The [boundary examples](../../lean/D4Tests.lean) and [adapter regressions](../../tests/test_d4.py) cover exact fits, offset overflow and measurement drift.

Trust the reviewed definitions, kernel, extraction, codecs, checker environment and local driver. Updating the shared driver and restricted worker registration changes checker identities. Follow the [migration procedure](0010-local-trust.md#migration-and-evaluation) before reusing prior evidence. This model does not implement a byte interpreter or verify scalar encoding, allocation, absolute pointer arithmetic, scratch space, spills, a native stack or execution cost. It supplies no hardware, public admission or release guarantee.
