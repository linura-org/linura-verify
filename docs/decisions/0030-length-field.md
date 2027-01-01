# 0030 · Check a length-prefixed binary field

> **Current cross-reference.** [A8](../../ROADMAP.md#identifier-inventory) covers the indexed reads and slice bounds below. A13 tracks the additional connection from Rust parser expressions to those semantics.

The [binary parser workload](../../ROADMAP.md#workloads-beyond-arithmetic) asks whether one read can deliver exactly the declared bytes, leave the rest available to the caller and detect overflow before truncation. For example, `01 00 2a 00 00 63` yields payload `2a`, consumes three bytes and leaves `00 00 63`. Reading again yields an empty payload and leaves `63`.

## Contract

Use an immutable byte slice of any finite length. The two-byte little-endian header gives a payload length `n`. The protocol uses an unsigned 16-bit count for the **total consumed** as well. A wider host index must still enforce this protocol limit.

| First applicable condition | Outcome |
| --- | --- |
| Fewer than two bytes | Short header |
| `2 + n > 65,535` in mathematical integers | Length overflow |
| `2 + n` exceeds the available size | Short payload |
| Otherwise | Borrow bytes `[2, 2+n)`, report `2+n` consumed and return the entire suffix starting there. |

Errors return no partial view. A 65,533-byte payload fits exactly. Trailing input can make the original slice longer than 65,535 bytes without changing the consumed count.

## Proof boundary

[SliceBounds](../../lean/SliceBounds.lean) models an initialized sequence of any element type by its length and a function on valid indices. An attempted read outside the view returns no element. A span gives the start, count and a proof that the end fits. `viewRead` translates each valid index into the containing slice. `partition` accounts for the suffix. A buffer can expose its initialized prefix this way while keeping its unused capacity out of the view.

[LengthField.total](../../lean/LengthField.lean) covers every such byte slice. The parser guards each header fetch with a proof of availability. `headerFits` bounds the decoded length. The executable checks compare with remaining word capacity and remaining slice length before constructing a span. The contract uses mathematical end offsets independently. A successful result carries both bounds and the theorem identifies every payload and suffix byte in the original slice.

The parser terminates without recursion. Each guard, header byte fetch, decode and range construction contributes one event. The longest path takes seven steps. The error paths take one, five or six steps. These units exclude copying bytes into the test output. They give no CPU time or physical allocation guarantee.

## Reproduce the comparison

Use the [pinned offline build](../../CONTRIBUTING.md#local-checks). Record `git rev-parse HEAD`, run `make check` and retain the `Length field` result and [I1 samples](0013-replay-measurements.md). The [driver](../../tools/length_field.py) binds the subject, input corpus and reference output by digest. The three phases use the same 66,075 cases. They include every possible two-byte header without a body, the empty slice, every one-byte input, all one-byte payload values and selected larger exact, truncated, overflowing and trailing inputs.

- `parser.model` builds the [Lean proofs and tests](../../lean/LengthFieldTests.lean), audits transitive axioms under the existing `propext` allowance and compares model output with the Python specification.
- `parser.rust` runs conventional tests on [the parser](../../profiles/parser/field.rs). The [driver](../../profiles/parser/corpus.rs) checks view identity against the original slice. Both optimization levels 0 and 3 must match every result, including the split positions and bytes.
- `parser.controls` rebuilds both configurations with an alternative decoder using a shift and bitwise OR, then with a decoder that wraps the total and uses saturating subtraction to recover the payload length. The first must agree on every case. The second must differ on exactly the four overflow trials. The two bytes `fe ff` suffice to make the faulty decoder return an empty field. Lean proves that this result violates the contract.

The [additional correspondence phase](0110-checked-slice-projection.md) checks ordered guards and result expressions from the current immutable field body. Its universal theorem starts at the extracted expression language.

This experiment trusts the reviewed model, test transport, local checkout, Lean and Rust tools, standard library and host. Rust uses checked addition and safe slice splitting. The universal theorem starts at the Lean model. The corpus tests the connection to Rust on selected inputs. Borrow checking, lifetimes, general Rust extraction, native execution guarantees and independent reproduction remain open. No result enters the public replay or qualification decision.
