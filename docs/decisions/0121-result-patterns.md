# 0121 · Check exhaustive Rust result patterns and bound payloads

## Decision

A correct [nested scan](0055-field-sequences.md) can still tell its
caller the wrong error or position. The [Rust driver](../../profiles/parser/repeated.rs)
now computes the terminal observation in one exhaustive match. A12
checks this projection independently of the scanner and preserves the
existing binary transcript. The [A5 scalar profile](0020-scalar-signatures.md)
and public R0 rules are unchanged.

The [extractor](../../tools/result_patterns.py) accepts a bounded
`Result<usize, sequence::Failure>` match. The success arm binds one
position. Each error arm destructures the failure record and selects one
of the three named parser errors. Record fields can appear in any order
and use shorthand or explicit aliases. Resolve bindings within their own
arm. Refuse missing, repeated, ambiguous and unknown fields and arms.
Guards, wildcards, alternatives, macros and arbitrary expressions remain
unsupported. The source limit is 65,536 bytes. Preserve the source and
original byte spans for each arm and result expression.

The tuple result carries a literal byte tag, a depth and a position.
The latter two can read their corresponding binding or select a
nonnegative literal up to 255. The caller and its test module have a
separate reviewed byte identity. Require review of any change to the
dispatch, integer conversions or serialization. No evidence transfers
between distinct spellings solely because they project alike.

## Proof

[Lean](../../lean/ResultPatterns.lean) searches arms in order. Require
exactly four arms and the specified output on each distinct constructor.

| Constructor | Tag | Level | Cursor |
| --- | --- | --- | --- |
| Success | 4 | 0 | success position |
| Short header | 0 | failure depth | failure offset |
| Length overflow | 1 | failure depth | failure offset |
| Short payload | 2 | failure depth | failure offset |

Tag 3 remains reserved for emitted views. For arbitrary natural positions
and depths, the projected output agrees with this table. A separate
decoder recovers the original fault and position without the input bytes.
For the scanner this gives a grammar derivation and the exact success or
failure position condition on the recovered result. The transitive axiom
audit permits only propositional extensionality.

## Validation and limits

Run `python3 -I -B tests/test_result_patterns.py` for the
[extraction and measurement controls](../../tests/test_result_patterns.py).
Run `make check` for the isolated build. The `sequence.patterns` phase
binds the scanner subject, corpus, outputs, source spans and proof inputs.
Compare 270 decisions from seven extracted programs, all 256 ordered
four-arm selections with repetition and seven malformed projections.
Require 27 positive decisions, including the 24 permutations.

The original and six alternate Rust drivers run at both optimization
levels over all 16,153 scanner cases. Reordering arms and renaming
bindings preserve the transcript. Swapping the two truncation errors
changes 14,492 cases. Losing the success cursor, overflow depth or short
payload offset changes 310, 996 or 1,019 cases respectively. Require
the predicted transcript for each change, including all preceding views.
The Rust test checks maximum depth and position before serialization.

The proof covers projected semantics at L1 and L4. It assumes extraction
fidelity and the selected Rust types. The driver converts positions to
32 bits only for its bounded corpus. Arbitrary host-sized serialization,
general enum support, compiler preservation and release qualification
remain open. Neither a passing experiment nor a recording of it changes
admission.
