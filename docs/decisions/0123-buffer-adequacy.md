# 0123 · Do both rejection guarantees matter for a full buffer?

## Question and scope

The [initialized buffer](0041-fixed-buffer.md) must return the rejected
byte and preserve the original buffer. Can a check of either guarantee
alone detect faults in the other? Extend the [X5 method](0065-specification-mutations.md)
to state changes and successive rejections. Compare the same 1,030 trials,
4,939 attempted pushes and 2,055 rejections for each implementation.
The other 2,884 pushes must succeed with the expected state. Invalid
framing, missing attempts, changed lengths and inconsistent read probes
abort the comparison before classification.

Run the original and the existing overwrite control unchanged. Reuse
their checked transcripts. Compile two additional implementations that
return zero on rejection, one with each storage policy. Rust 2024 on
x86-64 Linux runs each at optimization levels 0 and 3 with overflow checks.
Require complete agreement between both settings and the independently
predicted output for each implementation.

## Comparison

The [driver](../../tools/buffer_adequacy.py) compares each observed state
with its immediate predecessor in the same execution. At capacity every
slot is visible. A rejected write can corrupt the input to the next push.
Comparing that next push with the original implementation would attribute
the same corruption to multiple steps even if the second push did nothing.

First keep both requirements and vary the implementation. Then keep the
observations fixed and remove one requirement at a time. Restore both and
require identical failure counts and first counterexamples. These changes
are local to the experiment. Keep the original [push theorem](../../lean/FixedBuffer.lean)
and all existing replay and correspondence checks.

| Implementation | Failures with both | Preserve only | Return only |
| --- | ---: | ---: | ---: |
| Original | 0 | 0 | 0 |
| Overwrite the last byte when present | 1,543 | 1,543 | 0 |
| Return zero | 2,047 | 0 | 2,047 |
| Apply both changes | 2,053 | 1,543 | 2,047 |

The first storage witness is trial 256, capacity one, attempt one
using zero-based indices. The stored zero changes to 13 on rejection.
The first return witness is trial zero, capacity zero, attempt one.
The offered byte is 13 but the implementation returns zero. The two
failures can overlap. A zero count means the implementation survived
this check on the supplied corpus. It establishes no general equivalence.

## Verification and reproduction

[Lean](../../lean/BufferAdequacy.lean) projects a full model push to
the backing values and returned element. It proves that the conjunction
restores the original pair equality and characterizes exactly when each
single intervention is invisible, including equal-byte writes and returns
of an offered zero. The axiom audit allows only propositional extensionality.
Compare both clause verdicts against Python on all 8,220 records.

Run `python3 -I -B tests/test_buffer_adequacy.py` for the
[controls](../../tests/test_buffer_adequacy.py) and `make check` for
native replay. Retain the `Rejection guarantees` line and `spec.buffer`
measurement with the revision, build pins and host details. The measurement
binds all four Rust sources, complete observations, checker and B2 subject.
Its duration excludes the two reused campaigns measured separately.

This study tests observable rejected state and value. It adds no theorem
about mutation traces, Rust extraction, allocator behavior, compilation or
release eligibility. It does not establish independent reproduction.
