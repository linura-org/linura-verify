# 0137 · Map the fixed-buffer source obligations

## Decision

A15 needs a checked correspondence boundary for the real fixed-buffer source,
not just a model or a lexical body inventory. The adapter in
`tools/buffer_source_map.py` authenticates `profiles/buffer/fixed.rs` and maps
the const-generic `Buffer` declaration plus its `new`, `as_slice`, `get` and
`push` methods. It binds exact byte spans and digests for every method and
requires the initialized array, private length, bounded view, checked read and
unchanged full-buffer push obligations.

The mapper is intentionally strict and finite. It rejects a missing field,
unsafe-code allowance, altered view receiver, changed store or length update,
and duplicate or missing method. It reads the actual repository profile and
does not infer semantics from a summary or terminal state.

## Acceptance and limits

`python3 -I -B -m unittest discover -s tests -p 'test_buffer_source_map.py'`
runs against the real `profiles/buffer/fixed.rs` when present, exercises four
mutations, path and unsafe controls, and runs the CLI against the repository
root. `python3 -m py_compile tools/buffer_source_map.py tests/test_buffer_source_map.py`
is also required.

This is diagnostic source correspondence, not a Rust parser, compiler proof,
unsafe-code guarantee, allocator result, native execution result or release
qualification. The existing model, Rust differential, buffer expression proof
and allocation observations remain separate. The mapper gives no authority to
weaken those checks and future generalized extraction must preserve the same
strict rejection boundary.

