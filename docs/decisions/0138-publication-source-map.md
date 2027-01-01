# 0138 · Map atomic publication handoffs to the C5 harness

## Decision

The C5 model and its Rust transcript must remain separate, but the reviewed
publication harness still needs an explicit source boundary. The adapter in
`tools/publication_source_map.py` authenticates the real
`profiles/publication/handoff.rs` source, records exact spans for the polling,
producer and consumer regions, and binds the required memory-order pattern:
acquire polling, release publication, relaxed payload access and release free
handoff.

The map requires three atomic counters, one stamped payload store, one payload
read, the two matching waits, the unsafe-code prohibition and the complete
obligation set. Replacing an acquire or release with relaxed, strengthening the
payload read, changing the source path, or allowing unsafe code is rejected.

## Acceptance and limits

`python3 -I -B -m unittest discover -s tests -p 'test_publication_source_map.py'`
runs against the real publication profile and rejects four memory-order
mutations, path changes and unsafe-code permission. The CLI emits only a
diagnostic mapping with source and span digests. The existing C5 abstract model,
Lean checks, native transcript and driver identity remain mandatory and are not
replaced by this map.

This is not a Rust parser, compiler or hardware memory-model proof. It does not
establish that the source compiles, that atomics implement the assumed model on
every target, or that a transcript qualifies a release. It only closes a
source-to-experiment binding gap for this reviewed harness.

