# 0110 · Check the field parser's borrowed slice expressions

## Decision

Check the [binary parser's](0030-length-field.md) ordered errors and
return values for every abstract input after translating its immutable
Rust body. Retain the executable comparison for actual Rust behavior.
This addresses a part of A at L2 and L4. No registry or admission
decision consumes this experiment.

[The extractor](../../tools/slice_source.py) reads the entire file,
including exact declarations and a single, optional inactive test module.
It uses R0's ASCII identifiers, rejects shadowing, and requires the Rust
2024 metadata build with unsafe code forbidden on the pinned host. A
consumer signature supplies member order, kinds and error identities.
A renamed function and result type exercise the same implementation.
New syntax requires review. Bounds are 65,536 bytes, 16 local statements
and 16,384 serialized bytes of live expressions after each statement.

| Rust operation | Abstract interpretation |
| --- | --- |
| Immutable byte slice | Start and count in the original input |
| Checked first chunk | Check that the fixed width fits. Return a chunk and advance the remaining view. |
| Constant index in a fixed chunk | Require a natural index strictly below the chunk width. Read at the chunk's original start plus that index. A two-byte array may use different chunks. Reject indexing an arbitrary slice or using a runtime index. |
| Two-byte decode | Read the two positions and multiply the high byte by 256. Preserve byte order. |
| Checked addition of a constant | Compare the unsigned operand with remaining 16-bit capacity before adding. |
| Checked split at a widened count | Check the count against the current view. Keep the original offsets in both results. |
| Fallible extraction | Record each guard with the named error in execution order, even when its value is unused. |
| Immutable copy and return | Resolve each typed binding and flatten named members in signature order. |

## Checked obligation

[SliceProgram](../../lean/SliceProgram.lean) gives partial reads a
distinct missing answer. The first failing guard determines the error.
Normalization removes addition by zero, preserving even missing answers.
Equality after normalization is sufficient for agreement. Some equivalent
rewrites will remain unrecognized. The consumer defines its own guard and
output requirements. Its correspondence theorem connects every accepted
program to the observed result of LengthField.parse and the contract on
every initialized input. The output includes both offsets, both lengths
and the consumed count. The consumer audits transitive axioms under the
existing propext allowance.

The trusted Rust interpretation includes tokenization, configuration,
type and library meanings, conversion to expressions and JSON decoding.
The pinned compiler, Lean build and executable, local checkout, transport
and host remain assumptions. This gives no general Rust semantics,
lifetime proof, physical pointer identity theorem, compiler correctness,
native work bound or release qualification. The existing model step bound
still belongs to LengthField. Nested calls and mutable buffers need
additional rules and evidence.

## Reproduction

Run `python3 -I -B -m unittest discover -s tests -p test_slice_source.py`
and the [pinned offline checks](../../CONTRIBUTING.md#local-checks) with
`make check`. The same parser task records `parser.correspondence`
alongside the [existing corpus](0030-length-field.md#reproduce-the-comparison).
The phase binds that subject, all twelve source identities, the extractor
and consumer, exact expression packet and expected decisions. Reconstruct
the subject from the model, Rust files, drivers and pinned context when
checking measurements. Matching stale model and projection records are
insufficient. Timing is diagnostic. It cannot replace fresh evaluation.

The original program, a copy and a reversed byte array decoded as big
endian must agree. The copy has the same extracted terms. The array
expression keeps an explicit index addition by zero. Its different term
must pass the proved normalization before agreement. All three run at
optimization levels zero and three across 66,075 inputs. Compile and
reject nine projections separately. They switch guard order, byte order,
increment, error tag, borrowed views, split count, consumed value, repeat
a header byte or add a new guard. A structural mismatch alone establishes
no counterexample.
For the priority mutation, the two bytes `fe ff` exercise both overflow
and truncation. A changed implementation must trigger a review of the
mutation sites independently of the extractor.
