# 0111 · Relate checked buffer expressions to initialized storage

## Decision

Check the [fixed buffer](0041-fixed-buffer.md) from its Rust source
through a bounded program of access and mutation expressions. Keep the
original model, Rust observations, overwrite and spare-read controls.
This is A work on L2 and L4 with a reusable invariant for B.

[The source adapter](../../tools/buffer_program.py) accepts a private
array of bytes, a private length, one const capacity and the four
operations of the fixture. The parameter names can change. Typed
positions refer to length, capacity or a literal. Byte expressions
refer to the incoming value or a literal. The adapter retains the order
and multiplicity of stores and length updates. A return in the rejection
branch must precede every mutation. Unknown effects, extra items,
configuration changes and unexpected assignments stop extraction.

Use the existing R0 identifier and source limits. The capacity uses
an uppercase identifier. Literals are decimal values through 255. Allow
at most twelve mutation statements, one optional inactive test module,
no strings or comments and no unsafe code. Require every control to
compile as a library under the pinned Rust 2024 metadata configuration.
The native trials use representable arrays and host indices.

## Proof obligations

[BufferProgram](../../lean/BufferProgram.lean) interprets the program
over the existing initialized storage type. The interpreter checks a
write index against capacity and an update against remaining space.
On failure it gives no next state. An ordinary Rust rejection instead
returns both a state and the rejected byte. The consumer defines the
accepted programs independently of the source packet.

| Obligation | Verified result on every accepted program |
| --- | --- |
| Initialization and shared access | Creation agrees with empty zero-filled storage. The exported view is the visible prefix. Reads match the model for every natural index, including hidden slots. |
| Capacity | Equality and greater-than-or-equal against capacity give the same guard for valid states. |
| Successful operation | The ordered store and publication return precisely the state of FixedBuffer.push. This includes untouched spare slots. |
| Rejection | The original state and supplied byte are returned even at capacity zero. |
| Repeated updates | Folding the checked attempts gives the state from FixedBuffer.extend for every finite byte sequence. |

The theorem covers values and state. Work units and traces remain those
of the model. The adapter, meaning of Rust library operations, packet
translation, build and execution tools and host remain trusted. The
transitive proof audit allows only propext. This supplies no ownership
or aliasing proof for arbitrary Rust, unsafe implementation guarantee,
allocation guarantee, native time bound, external reproduction or release
qualification.

## Reproduction

Run `python3 -I -B -m unittest discover -s tests -p test_buffer_program.py`
and [the pinned offline checks](../../CONTRIBUTING.md#local-checks) with
`make check`. The buffer task checks fifteen compilable programs.
The original, an equivalent guard with reversed operands and an
explicit addition must pass the Lean check and match the original
1,030 trials at both optimization levels. Reject twelve changes to
initial bytes, initial length, view boundary, read receiver, read
index, capacity guard, rejected value, store position, stored value,
increment size, effect order and omitted publication. Refusal establishes
a missing match. It need not demonstrate a runtime counterexample.

The additional `buffer.correspondence` phase binds the original subject,
every source identity, extractor and consumer files, exact expressions
and predicted decisions. Recompute the subject from the original fixture
and model inputs before comparing diagnostic measurements. Owned and
partial-construction fixtures continue to use their existing contracts.
Reports cannot authorize replay.
