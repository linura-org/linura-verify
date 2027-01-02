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

## Later extension · Replay against exact source bytes

The original graph remains a lexical diagnostic. Different comments can
produce identical bodies, edges and byte spans. The repository command now
adds a `linura-verify.rust-source-manifest/v1` manifest. It lists each
relative path, byte count and lowercase SHA-256 of the raw source, sorted
by path. Hash the [canonical JSON](../../tools/evidence.py) of the manifest,
including its terminating line feed, for `source_manifest_sha256`.

Save the command output and replay it against the current checkout.

```sh
python3 -I -B tools/body_inventory.py > body-report.json
python3 -I -B tools/body_inventory.py --check body-report.json
```

Both commands accept an optional final checkout path. Replay reads the
same bounded lifetime profile with the fixed root `main`, rebuilds the
inventory and compares the complete saved output byte for byte. It reads
at most one byte beyond the expected size. A change to a comment, a
reordered or incomplete manifest, a substituted body or a stale digest
fails replay. The report cannot select files or roots.

A bare graph can be checked for consistency or bound to any supplied source
that reproduces it. It cannot establish which bytes were used historically.
Bound validation requires current source bytes. This check grants no
admission, semantic Rust correspondence or release credit.
