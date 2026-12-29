# 0012 · Select source proofs from a typed inventory

The [A1/v1 inventory](../../lean/A1Entries.lean) is the first experiment on [Track A](../../ROADMAP.md#delivery-order). Run `make check` with the [pinned tools](../engineering.md#offline-build). The build prints an `A1 replay` record only after the full inventory passes. Public planning, proof packets, stored results and policy-bound replay retain their existing M0 and R0 scopes.

## Contract

[threshold](../../profiles/a1/threshold.rs) takes two bytes in the order `value, limit`. It returns `value` when `value > limit` and zero otherwise. Equality takes the false arm. The true witness is (255, 254, 255) and the false witness is (255, 255, 0). These examples demonstrate branch reachability. The [proof](../../lean/A1Proofs.lean) splits on the guard for arbitrary inputs.

Each entry pairs a resolved source function, an M0 program, a natural-number specification and two branch witnesses. The [six obligations](../first-profile.md#obligations-for-the-example), byte domain, fault behavior, effects and source interpretation come from R0. A1 reuses the two original definitions and their proofs. The additional example needs no new operation or proof rule. A1 checks its own contracts. The separately configured [R0 case file](0007-source-decisions.md) applies only to the original public profile.

## From inventory to kernel

1. The consumer requires the two R0 units plus every file in the `profiles/a1` directory. The [driver](../../tools/a1.py) compares this complete, sorted scope with the typed inventory. Identifiers must be unique, valid and at most 48 characters long. The directory must contain only regular, nonredirected source files. A1 allows up to 16 entries in total. Every file defines exactly one closed function. The [parser](../../tools/r0.py) rejects imports, calls and unsupported syntax even in unreachable arms.
2. The consumer compares the rendered source byte for byte, records the original bindings and spans and runs the pinned Rust front end for the Linux x86-64 target. It uses the R0 dependency graph and statement projections. The subject binds the reviewed definitions, registry, checker, source maps, witnesses and compiler configuration. An index identifies a contract only within this inventory.
3. In a separate directory the restricted [producer](../../lean/A1Export.lean) exports one closed proof term per entry in inventory order. Only a bounded, canonical array of term graphs crosses into replay. The producer directory is removed first. The existing M0 packet reader and CLI do not accept this development format.
4. The [restricted consumer](../../lean/A1Replay.lean) checks the count and reconstructs each expected proposition from its own inventory. The kernel checks the index bound, the exact source rendering, equality of the lowered model and all five model obligations through the [shared bridge](../../lean/SourceBridge.lean). Each proof starts in the same clean environment. The existing transitive axiom policy allows only `propext`. Failed checks cannot publish partial findings.
5. The [finite comparison](../../lean/A1Corpus.lean) checks the source interpreter, model and specification for all 65,536 ordered byte pairs per entry. Rust builds at optimization levels 0 and 3 with overflow checks enabled must emit the same bytes. The corpus is ordered by entry, first argument and second argument. The receipt identifies the subject, graph, proof bytes, corpus and audited roots.

The build removes a proof, substitutes another entry's term and swaps parameter declarations without changing the body. Each control requires the intended rejection and empty outputs. [Python regressions](../../tests/test_a1.py) also cover source selection, graph binding, partial reports and corpus truncation.

## Extending the experiment

Add the exact Rust file, a reviewed entry in lexical order and a theorem named `Fixtures.<entry>Claims` in the isolated proof module. This naming convention helps the producer find a candidate. It cannot select the consumer's goal. Keep new operations outside this experiment until their semantics and preservation proofs have been reviewed.

The consumer trusts the inventory, compiler inputs, reviewed source interpretation, proof kernel, tooling and host. The proof concerns the resolved source under that interpretation. Rust compilation and machine execution remain outside the theorem. The receipt is diagnostic only. It grants no authority to a stored result or a release. The shared driver and bridge change checker identity. Review new plans and follow the [migration procedure](0010-local-trust.md#migration-and-evaluation) before policy-bound use.
