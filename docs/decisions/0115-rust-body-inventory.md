# 0115 · Check complete Rust body inventories and control-flow edges

## Decision

A15 adds a bounded lexical inventory for the [lifetime caller](../../profiles/lifetime/calls.rs).
It complements the [A4–A6 flow audit](0066-control-flow.md). It neither
extends the source profiles nor supplies semantic call resolution.

Read up to 32 files, 65,536 bytes per file and 256 KiB overall, using the
A4 and R0 limits. Require at most 128 bodies, 128 nested delimiters or block
comments and 64 bytes per identifier. Record spans from the `fn` token to
the byte after the closing brace. Retain every discovered body, even when
the selected roots cannot reach it. Reject missing roots, empty inventories,
repeated names anywhere in the input, unbalanced delimiters, unsupported
items and declarations without bodies.

The scanner accepts the caller's ASCII spelling of free functions, inherent
methods, simple imports, external module declarations and data declarations.
It skips ordinary comments and treats quoted strings as opaque. Raw strings,
character literals, conditional attributes, generic function declarations,
nested function definitions and unsupported macros stop the scan. The
reviewed unsafe-code prohibition and the `assert!`, `assert_eq!`, `panic!`
and `vec!` spellings are recognized without expanding macros. The scanner
does not check Rust grammar, types, lifetime rules or generated code.

The repository command now binds the report to a deterministic manifest of the
exact profile bytes. Each manifest row records the relative path, byte count and
SHA-256, and the manifest has its own digest. Changing a byte changes the bound
identity even when the lexical graph happens to remain the same. This is a
source correspondence boundary, not proof of Rust semantics: the checker still
does not authenticate a compiler, generated code, types or lifetimes.

Edges are spelling matches for direct call syntax. Match receiver calls only
to methods and unqualified calls only to free functions. Keep explicit
paths and simple parameter or local bindings unresolved. In particular,
the helper's callback `apply` cannot establish a call to `Loans::apply`.
The report conservatively includes unmatched call-shaped syntax such as
constructors and library methods. Each unresolved site records its file,
caller, name and byte offset. An unresolved site is reported even in a
disconnected body. It leaves correspondence unsupported. No inference
about dynamic dispatch, closure bindings or execution follows from this graph.

## Acceptance and negative controls

The [tests](../../tests/test_body_inventory.py) check all seven bodies and
the diagnostic call graph in the real profile. They check disconnected code,
cycles, missing roots, duplicate names across files, misleading text in
comments and strings, malformed syntax and size limits. Three mutations
remove a return token, a failure propagation operator and a closing brace.
For each of the first two, select a body with exactly one such token and
check that its report loses the marker. Without a unique site the control
is invalid. The third mutation must fail delimiter validation.

From the checkout run:

```sh
python3 -I -B tools/body_inventory.py
python3 -I -B -m unittest discover -s tests -p 'test_body_inventory.py'
```

This is diagnostic evidence. It does not qualify the Rust compiler, native
execution, unsafe code or a release profile.
