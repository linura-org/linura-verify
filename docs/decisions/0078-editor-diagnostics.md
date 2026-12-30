# 0078 · Host-independent editor diagnostics

## Decision

The existing extraction error record is the only input to the editor adapter.
The adapter accepts only the reviewed extraction format, relative crate file
names and byte offsets. It emits one deterministic diagnostic with an LSP
compatible range, UTF-16 character conversion, severity, code and message.

Host paths, source excerpts, callee names and arbitrary fields are rejected.
A missing source location is represented at (0, 0) without inventing a
position. An INCONCLUSIVE result is marked partial. The output is routing and
display data only; it cannot authorize proof, admission or release.

## Reproduce

tools/editor_diagnostics.py is exercised with the existing tools/extract.py
diagnostic records and eight focused negative and positive tests. Run:

python3 -I -B -m unittest discover -s tests -p test_editor_diagnostics.py

The adapter does not provide an LSP server or a remote service. A future
editor integration can consume this stable envelope while local replay remains
the authority.
