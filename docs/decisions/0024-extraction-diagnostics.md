# 0024 · Locate extraction failures in Rust modules

> **Current cross-reference.** The [I9 editor adapter](0083-editor-diagnostics.md) adds document positions to failures from the shared inspector, including [A6 guarded returns](0026-guarded-returns.md).

The [A4 inspector](0019-rust-extraction.md) and [A5 scalar profile](0020-scalar-signatures.md) share a parser and resolver. For [Q06](../qualification.md#2-adversarial-qualification-matrix), an editor needs the missing rule and location even if a disconnected function fails. Parsing a human error message would couple editors to its wording. Use the existing source error fields and keep stdout reserved for a complete graph.

```sh
python3 -I -B tools/extract.py profiles/a4 --entry missing --diagnostics json
```

On extraction failure the command exits 1 with empty stdout and one JSON object on stderr. The example selects an unknown root, so no source position applies. Correct the entry to `twice` to obtain the usual graph. Argument usage errors still exit 2 with help text. Omit the option for the original text diagnostics.

The `linura-verify.extraction-error/v1` format records the selected `profile`, first failing `stage` (`read`, `extract` or `recheck`), `reason` and human-readable `detail`. A source error also supplies the crate-relative `file` and zero-based byte `offset` in the original UTF-8 input. An offset may point to the end of the file or the enclosing function. For example, an unresolved direct call reports `UNSUPPORTED` at the start of its path. Malformed input can give `INVALID`. Resource limits and failure to obtain a stable inventory give `INCONCLUSIVE`.

Use the structured fields for routing and display the detail as text. JSON diagnostics omit host paths, source excerpts and callee names. Keep the report private when module names are sensitive. Extraction remains a local inspection and grants no proof or release authority.
