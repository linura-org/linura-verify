# 0072 · Compare scalar calls across modeled and compiled execution

> **Current cross-reference.** G3 compares the event streams. [Independent repeats](0097-scalar-repeat.md) preserve each run so a differing call can be located.

Extend the [scalar pairs](0048-scalar-pairs.md) experiment to retain enough information to identify a wrong call even when neighboring results agree. An ordered call trace is the observation unit for these pure functions. The experiment has no public input or admission interface.

## Freeze the observations

The [corpus](../../tools/scalar_pairs.py) fixes the sorted function order, argument grids and mathematical result for 1,105 calls per profile. It includes every signed and unsigned 8-bit input in both directions, wider boundary points through 128 bits and one disconnected function. The ten integer types each have an underflow and an overflow. The argument list includes the direction as zero or one.

| Run | Event for the same input | Comparison |
| --- | --- | --- |
| Python arithmetic | Function, arguments and exact value or directed fault | Independent of extractor tags and instruction execution |
| [Linked Lean execution](../../lean/ScalarPairs.lean) | Profile, function, actual typed frame, source result and F3 result | Each column must agree with the arithmetic oracle, including fault direction. The two profiles must agree in order. |
| Reviewed Rust on the host | Function, actual arguments and returned value or caught panic | Project both arithmetic faults to `fault` on this edge only. A panic cannot distinguish the two directions or establish its cause. |

The [driver](../../tools/execution_traces.py) compares coordinates and outcomes before accepting any run. It reports the first unequal event with the run label, zero-based position and expected and observed records. Missing, truncated, reordered and extra events fail. Output limits, timeouts, missing runs and unexplained disagreements fail the experiment. Keep affected configurations out of qualification pending investigation.

## Pin and repeat

Use `make check` for one complete pass and `make benchmark` for the measurement workflow. The repository pins [Rust](../../rust-toolchain.toml) and [Lean](../../lean-toolchain). Build both reviewed templates for `x86_64-unknown-linux-gnu` at optimization levels 0 and 3 with edition 2024, baseline `x86-64`, checked overflow and unwinding. Check the compiler host, release and declared target features (`fxsr`, `sse`, `sse2`). Use fresh staging directories and relative build names for stable image identities.

Retain the three `scalar.*` measurements plus `trace.controls` and `trace.q09`. The latter two include the corpus and harness subject, tool versions, compiler fingerprint, build options, host kernel and architecture, six executable digests, linked and native stream digests, first injected divergence and submitted trace digest. The common native digest represents four independently checked equal streams. I1 measures wall and CPU time per phase and rejects changes between repetitions. This records the built images and configured processor features. Host hardware, system libraries and runtime loading remain assumptions.

Both trace phases must match the sample’s kernel, architecture and Python version. Check the target and toolchain against the repository pins, including the Lean archive. For a fresh run, also require the worker to match the current host. A saved sample can be inspected on a different kernel or Python version. This consistency check cannot authenticate the recorded host or permit pooling across environments.

## Retain a failure and test Q09

At level 3 a separate build changes only the observer for the expression form. It prints zero when `shift_u8(0, false)` panics. The first difference must be event 592, changing `shift_u8 0 0 fault` to `shift_u8 0 0 0`. Require all other events to agree. The [single-call reproducer](../../profiles/trace/reproduce.rs) compiles separately against the same source, asserts the panic and repeats the wrong report without the grid driver. This is a deliberate observation error. It establishes no compiler defect.

For [Q09](../qualification.md), require successful isolated [A5 source replay](../../lean/A5SourceReplay.lean) on the genuine table. Keep that expected table fixed and supply all 1,105 matching expression-form level-3 calls as JSON pairs of input key and result in the proof slot. Require the precise A5 row rejection and empty checked and inventory outputs. The [regressions](../../tests/test_execution_traces.py) also reject an unrelated failure, partial output and accidental acceptance.

The profiles share the extractor infrastructure, typed semantics and parts of the harness. Trust the checkout, compiler, host, linked interpreter and observers for these diagnostics. Only complete calls are visible. Instruction-by-instruction behavior, compiler correctness, other targets, deployed devices and untested inputs remain open. No execution trace can discharge a proof obligation or change the trusted replay policy.

[Offline repeats](0097-scalar-repeat.md) preserve the six Rust streams for a separately pinned comparison. Rebuild the full proof suite independently.
