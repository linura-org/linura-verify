# 0083 · Route extraction failures to the original document

> **Current cross-reference.** The [I9 adapter](../../ROADMAP.md#identifier-inventory) maps [source diagnostics](0024-extraction-diagnostics.md) to a document revision. The A4–A6 labels select the underlying inspectors.

## Decision

Use the [local source inspector](0024-extraction-diagnostics.md) for A4,
A5 and A6. Select `--diagnostics editor` to map the first failure to the
original document in memory. Keep the existing text and JSON modes, exit
codes and successful graph bytes. The [adapter](../../tools/editor_diagnostics.py)
performs no file lookup. Standalone replay needs neither an editor nor a service.

## Reproduce

Run the byte profile on a scalar fixture, then choose the matching profile.

```sh
python3 -I -B tools/extract.py profiles/a5 --entry minimum --diagnostics editor
python3 -I -B tools/extract.py profiles/a5 --profile a5 --entry minimum --diagnostics editor
```

The first command exits 1 with empty stdout and one canonical JSON record
on stderr. Look for `UNSUPPORTED` in `lib.rs` at byte 12. The second exits 0
and writes the complete graph to stdout. Usage errors still exit 2 with
ordinary argument help.

## Display contract

The experimental `linura-verify.editor-diagnostics/v1` envelope contains
the selected profile, failing stage and exactly one diagnostic. The code
determines severity. `INVALID` is an error (1), `UNSUPPORTED` a warning (2)
and `INCONCLUSIVE` information (3). Only the last sets `partial`. Display
only reviewed static messages or the fixed fallback for that code.
The adapter never copies an arbitrary exception, source text or callee name.

* A located source error includes the crate-relative `file`, original zero-based
  byte `offset` and lowercase `sha256` of the complete document bytes. The
  diagnostic's zero-width `range` has zero-based line and UTF-16 character
  coordinates. Count CRLF once and treat lone CR or LF as a line end. The
  valid prefix also locates the first invalid UTF-8 byte or end of file.
* A workspace error omits these fields and the range. Show it at workspace
  level. Examples include an unknown entry, a failed read and an inventory
  that changed on recheck. Never underline the first character by default.

Use `decode(data)` to check the bounded canonical message shape. Before
displaying a located diagnostic, match its relative name against the current
workspace and call `decode(data, sources={name: document_bytes})` with that
document's exact bytes. This recomputes the digest and position. Discard
stale output and request fresh inspection when any input changes. The digest
covers one document. It cannot authenticate the sender or detect changes to
other modules. Keep module names and digests private.

Run the [focused tests](../../tests/test_editor_diagnostics.py) with
`python3 -I -B -m unittest discover -s tests -p test_editor_diagnostics.py`.
They include disconnected modules, supplementary characters, malformed
input, stale snapshots and linked profile checks. This is display data only.
It provides no LSP server, proof, admission result or release permission.
