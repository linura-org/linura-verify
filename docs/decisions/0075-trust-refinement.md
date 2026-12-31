# 0075 · Check a replacement for disposition priority

## Decision

[Metadata evaluation](../../tools/evidence.py) calls [`summarize`](../../tools/replay.py) to turn checked claim keys, refutations and outstanding findings into one disposition. J15 compares this step with a table evaluated by a separate Lean worker. One experimental client uses the replacement only after proof replay. A second client still calls Python for a required key outside the replacement domain. Public consumers continue to use Python.

The consumer fixes the [J1 priority rule](0011-admission-model.md), input ordering, verdict tags, checker files, pinned toolchain and two dependency graphs. The [driver](../../tools/trust_refinement.py) hashes both graphs, including the candidate table, and gives the worker its expected scope separately from the candidate. A proof packet cannot choose a verifier, add an assumption or supply an output vector.

## What the proof covers

A candidate stores sixteen base-five digits in one natural number. The index bits from high to low mean valid, refuted, unsupported and complete. Digits zero through four mean invalid, refuted, unsupported, inconclusive and accepted. For example, index 9 is valid and complete with no refutation or unsupported condition. It must return digit 4. Index 10 has an unsupported condition and must return digit 2.

The producer supplies the table and a closed proof term, `Eq.refl Nat table`. The [isolated worker](../../lean/DispositionReplay.lean) checks that term as the equality of the independently computed J1 reference and the candidate. The kernel must reduce both sides. A reflexivity proof for a wrong table fails. [`replacePriority`](../../lean/DispositionTable.lean) proves that the table has no extra digits, agrees with `Admission.priority` on all sixteen indices and preserves the typed classification for every summary. The worker uses the existing term decoder, fresh kernel declaration and transitive axiom audit permitting only `propext`.

The same worker evaluates all 2,048 mask combinations. Python independently constructs sets and invokes the original implementation. The two sides share the meaning of the masks and the tag convention.

| Mask | Domain |
| --- | --- |
| Required | Four subsets of the bridge claim on CPU and GPU, including the invalid empty set |
| Proved and refuted | Eight subsets each, allowing an extra foreign target and contradictory findings |
| Flags | Eight subsets of open, unsupported and invalid |

The comparison checks all ordered outputs and reports the first mismatching mask. It tests the Python implementation and projection on this finite domain. The proof concerns the typed priority step. It does not verify Python, the projection from arbitrary metadata, the rest of the admission rules or a deployed checker.

## Remaining trust and controls

The experiment uses the existing reverse dependency indexes for both inventories. Only `priority` changes. Its dependent `decision` needs a fresh check. The `retained` client keeps the original Python edge. The host, decoder, kernel and J1 model remain shared. The harness still uses Python for staging, hashing, translation and differential comparison. The checker inventory and stable checkout remain trusted. An unchanged node name alone cannot authorize a different premise. Changing the build or isolation driver also changes public checker identity, so follow the [migration procedure](0010-local-trust.md#migration-and-evaluation) before policy-bound use.

Run `make design` for the [regressions](../../tests/test_trust_refinement.py) and `make check` with the pinned tools for replay. Keep the `J15 disposition refinement` line and `j15.original`, `j15.replay` and `j15.controls` measurements together. A missing proof leaves the replacement inconclusive. The controls also require rejection of stale scope, self-reported verifier and outputs, a substituted table with an old term and a fresh term for the same incorrect table. Each rejection must leave both worker outputs empty. No fallback to the original client is allowed. A match is diagnostic and grants no admission or release authority.
