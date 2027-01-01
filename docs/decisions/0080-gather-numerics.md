# 0080 · Check the arithmetic of a tiled gather

> **Current cross-reference.** G2 checks arithmetic conditional on the [G1 gather](0054-workgroup.md). GPU execution belongs to [G5](../../ROADMAP.md#identifier-inventory).

## Decision

Add a CPU numerical pass after a successful [G1 gather](0054-workgroup.md). Keep the launch, schedule, group barrier, padding and disjoint storage rules unchanged. Use byte inputs and a byte pad. For each active index, let `x` be the original byte and `y` its gathered right neighbour. Compute `(x + x) + y` in two explicit modes.

* In checked mode, use [M0's byte addition](../../lean/M0.lean) for each step. Stop that lane on the first overflow and identify the addition that failed. Other lanes still report their own outcomes.
* In wrapping mode, reduce after each addition modulo 256. Record this result even for a lane with a checked fault.

For `x = 127`, a neighbour of 1 gives 255 in both modes. A neighbour of 2 overflows the second addition and wraps to zero. The pair `(128, 0)` wraps to the same byte and overflows the first addition. Keeping the stage distinguishes these failures. A spare output has no numerical result at all.

## Proof

The [Lean model](../../lean/GatherNumerics.lean) works over all G1 launches of byte values. `exactMix` equates the checked status and repeated wrapping to a specification using natural numbers and one final modulus. `postExact` uses G1's output theorem to identify the actual neighbour for every active index and exclude writes outside the input. `independent` preserves these results across any two successful schedules.

`allFitExact` proves that every active lane succeeds in checked mode exactly when every mathematical sum `2*x + y` is below 256. This includes an empty input. A complete valid schedule may still contain arithmetic faults. The [driver](../../lean/GatherNumericsTests.lean) rejects an input or pad outside the byte range before running G1. On a G1 error it returns only the original diagnostic. The transitive axiom audit allows only `propext`.

## Experiment

Run `make design` for the [regressions](../../tests/test_gather_numerics.py) and `make check` with the pinned tools. The [Python oracle](../../tools/gather_numerics.py) uses G1's padded slice rotation and unbounded arithmetic. The [safe CPU fixture](../../profiles/gather/stencil.rs) computes its own peer indices from the original tiles using the lane remainder. It receives only successful launch inputs, width, pad and output capacity. It never interprets a schedule. Compare both checked-overflow Rust builds at optimization levels 0 and 3 against the same oracle. Lean independently executes the schedules and the numerical pass.

1. Exercise every ordered byte pair. Expect 16,512 successes, 32,768 first-addition overflows and 16,256 second-addition overflows. Check the stage, checked byte when present and wrapping byte independently.
2. Run 347 launch and schedule cases. Include all widths and final tile sizes, reordered groups, partial tiles, width one, empty input, spare slots, the grid limit and the boundary examples above. Of 323 successful schedules, 43 fit and 280 contain an overflow. Reject 22 invalid launches or schedules and two non-byte payload profiles without returning any lane values.
3. Reject swapped fault tags, an overflow presented as success, altered launch status, an invented spare write, truncated transcripts and mismatched measurements. Bind `g2.model` and `g2.cpu` to the same source, compiler, case and expected response identities.

This experiment assumes the G1 model and a separate postprocessing step. The host, fixture compiler, binary encoding and comparison harness remain trusted for the observations. No theorem links the Rust binary to Lean or establishes GPU execution, hardware barriers, fused operations, floating-point accuracy or performance. The diagnostic has no policy or release authority. Follow [checker migration](0010-local-trust.md#migration-and-evaluation) for the changed native harness identity.
