# 0112 · Check nested parser control effects independently of the decoder

## Decision

Relate the [recursive Rust scanner](../../profiles/parser/sequence.rs)
to the [existing report and grammar](0055-field-sequences.md). This
addresses A at L2 and L4. It tests the caller's behavior under the
single-field decoder premise. Keep the existing comparison against
absolute positions and containing limits, plus the separate logical
[continuation threshold](0081-sequence-frames.md).

[The source adapter](../../tools/sequence_program.py) reads the entire
module using R0's ASCII identifiers and source length ceiling. Require the
reviewed types, entry point, single loop and recursive call structure.
Bind the input view and current base by parameter name. Reject collisions
and unresolved references. Only the optional test module may follow the
entry point. Mutation controls must compile with the actual field module
as a Rust 2024 library with unsafe code forbidden.

| Effect | Accepted interpretation |
| --- | --- |
| Starting and terminal offsets | Start at zero and return the current absolute base on completion. |
| Failure position | Report the base of the current view before changing any cursor. |
| Emission | Append the current absolute header position and borrow the field payload. |
| Descent | Select only the payload, increase the base by two and decrease positive depth by one. |
| Child fault | Propagate the first failure without entering a sibling. |
| Sibling | Increase the base by the checked consumed size and continue on the entire remainder. |

Preserve the distinction between positive and nonzero tests of unsigned
depth. Lean proves both predicates select descent at exactly the positive
depths. A guard selecting only zero must fail the check. Accept both
compound and explicit addition of the consumed length. The interpreter
uses natural arithmetic. Acceptance fixes the operands and guards needed
for these operations. We make no arithmetic or termination claim for
rejected programs.

## Checked obligation

[The Lean interpreter](../../lean/SequenceProgram.lean) projects each
field call through LengthField.parse. Its simulation theorem relates
the required program to FieldSequence.scan at every fuel, starting base,
depth and input. For the child call use the proved header width. For
the next sibling derive the consumed length from the same field contract.
A failed descent keeps the recorded ancestors and suppresses the rest.

The consumer fixes the required effects and checks the chosen depth guard. The correspondence theorem
specializes the simulation at the original input size. Each accepted
program agrees with the complete report, satisfies the relational grammar
and abstract work bound, and gives genuine header positions and sizes.
The scanner and its three report constructors are now visible within Lean
so the proof can reuse them. Their definitions and all existing proof
requirements are unchanged. The transitive axiom audit allows only propext.

The Rust mapping, binding of field.rs to the decoder premise, compiler,
library operations, transport and execution host remain trusted. The Rust
fixture uses byte depths and host indices. This theorem establishes no
machine-level pointer identity, native stack bound, general Rust loop
semantics, qualification or admission result.

## Reproduction

Run `python3 -I -B -m unittest discover -s tests -p test_sequence_program.py`
and [the pinned offline checks](../../CONTRIBUTING.md#local-checks) with
`make check`. The `sequence.correspondence` phase binds the original
source and configuration subject, wrapper, controls, projected programs,
proof and expected decisions. Require three positive implementations to
match all 16,153 trials at both optimization levels. Compile and reject
one change to each of twelve effects. Require distinct, complete mutation
coverage. Preserve the two prior controls for resetting the error offset
and discarding child faults. Those two also compare full faulty transcripts.
A rejected projection alone need not exhibit a runtime counterexample.
Recompute the original subject and projected controls when checking
measurements. Diagnostic rows never grant verification authority.
