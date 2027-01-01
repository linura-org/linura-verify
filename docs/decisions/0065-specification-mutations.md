# P0 · Can the specification distinguish the wrong implementation?

> **Current cross-reference.** In ADR 0065, P0 means the [roadmap audit of existing guarantees](../../ROADMAP.md#p0--audit-existing-guarantees). [X5](../../ROADMAP.md#identifier-inventory) covers the counterexamples and specification mutations.

## Decision

Run two experiments on the existing [credit](../../lean/Arithmetic.lean) and
[length field](0030-length-field.md) requirements. First hold the requirement fixed
and change one implementation. Then keep the bad implementation and input sequence
fixed and remove one clause. Restore the clause and require the original failures
and first counterexample. Every change stays within this diagnostic.

| Requirement | Implementation | Weakened clause | First distinguishing input |
| --- | --- | --- | --- |
| Credit returns the saturated sum in byte range | Always return 255 | Keep the range and remove equality to the sum | At (0, 0) the required result is 0 |
| Parse the full field or report the specified error | Always report short header | Check only returned fields and remove obligations for errors | The two bytes 00 00 encode a valid empty field consuming both bytes |

[SpecMutations](../../lean/SpecMutations.lean) proves that the constant satisfies
the range everywhere. It splits the existing parser contract by outcome and proves
that restoring the error clause recovers the original contract. The original parser
reaches success on the witness. The failing parser satisfies the implication for
every slice because it never returns a field. Even a nonempty input domain can
leave a clause untested.

## Reproduction

Run `make check`. The A1 build retains the [Q04 and Q21 checks](../../lean/SourceTests.lean)
for a missing input and an empty behavior relation. The parser replay compares
complete outputs including tails, errors and exact payloads. The additional
`spec.mutations` phase reuses the same parser work directory and binds its measurements
to that run. It audits the new Lean results with the existing propext allowance
and compares credit and its swapped form on every ordered pair with the Python
[fixture](../../examples/check_design.py).

Read the `Specification mutations` JSON line. The [driver](../../tools/spec_mutations.py)
retains the first counterexample, domain size, checks and failures for each arm.
Parser examples use the existing field transport in hexadecimal. Run `make design`
for regressions on missing behaviors, budget boundaries and changed records.

- **Detected** means a concrete counterexample. Restoring equality rejects the
  constant on 32,640 of 65,536 pairs. Restoring error obligations rejects the
  always-error result on 65,818 of 66,075 parser trials, including wrong errors
  on malformed fields.
- **Survived** means no example rejected the change under the weakened clause.
  Both weakened specifications allow the bad behavior. Keep the original requirements.
- **Equivalent** here requires the Lean argument that addition commutes for the
  swapped credit expression. This theorem concerns pure mathematical credit.
- **Unresolved** applies to the wrapping search stopped after 256 pairs. It has
  seen only inputs with a zero first operand. A separate 512-case regression
  reaches (1, 255) and detects wrapping. The full arithmetic suite also remains active.

The parser corpus is finite. The universal claims concern typed Lean models.
The Python diagnostics, test encodings, host and tools remain trusted for the
comparison. There is no new source correspondence, admission or release decision.
