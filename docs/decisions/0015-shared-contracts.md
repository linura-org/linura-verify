# 0015 · Check direct calls against a shared contract

[A2/v1](../../ROADMAP.md#composing-verified-components) is an offline experiment. Run `make check` with the [pinned tools](../engineering.md#offline-build). A successful run prints `A2 replay` after checking both Rust configurations, proof terms and caller dependencies. Public M0, R0 and the closed [A1 inventory](0012-entry-inventory.md) retain their existing language boundaries.

## What a caller may rely on

The import `crate::adjust` accepts every ordered byte pair. With adequate resources it must return the natural difference floored at zero without faults or external events. The [contract inventory](../../lean/A2Contracts.lean) defines two revisions. Revision v1 uses the existing arithmetic specification. Revision v2 explicitly selects zero when the second input exceeds the first. Their equal signatures alone establish no compatibility. The kernel checks agreement on every byte pair in both directions.

| Caller | Required observation | At (5, 2) |
| --- | --- | --- |
| [available](../../profiles/a2/available.rs) | `max(0, x - y)` | 3 |
| [shortfall](../../profiles/a2/shortfall.rs) | `max(0, y - x)` | 0 |

Each reviewed unit contains one direct tail call with two resolved parameter slots. Slots can be reordered or repeated. The [parser](../../tools/a2.py) keeps byte spans for the symbol and arguments. The Lean renderer must recover the exact caller text. The execution relation passes the ordered values to the selected closed provider and propagates its complete outcome and event trace. This syntax excludes cycles, nested calls, arbitrary imports, dispatch, argument effects and partial preconditions. The total, deterministic byte contract lets equality of results suffice for substitution because both sides already require the same domain, progress and empty trace.

## How replay works

1. The [original provider](../../crates/arithmetic-fixtures/src/remaining.rs) subtracts on equality. The [replacement](../../profiles/a2/strict.rs) returns zero on equality. Reuse A1's original proof term and produce only the [new proof](../../lean/A2Proofs.lean) in a separate restricted process. The packet carries no authority to select a provider or contract.
2. The [consumer](../../lean/A2Replay.lean) checks the provider source and model using the [same bridge as R0](../../lean/SourceBridge.lean). It applies the compatibility proof to the actual checked term and rechecks the selected contract. Each caller proof embeds the return to its required revision and the exact call mapping. The final goal states the caller's own result on the full domain. Each declaration starts in the clean environment under the existing axiom policy.
3. The driver binds contract revision, definition and checker inputs, target, exact source, mapping and proof bytes. The [Q14 comparison](../../tools/incremental.py) requires both roots to replay after either provider replacement or a change in the imported definition. Unchanged inputs reuse both in memory. A separate clean run must agree in every case, including restoration of the original inputs.
4. The [Rust harness](../../tools/a1.py) binds the selected implementation to the same import name. Each combination of two callers, two providers and optimization levels 0 and 3 must match the approved A1 table over 65,536 byte pairs with overflow checks enabled.

A valid addition proof must fail specifically at the shared contract. The original subtraction term cannot justify the replacement's different model. Swapping the second caller's argument order must fail after checking the first caller. All three failures must leave both output files empty. The [driver tests](../../tests/test_a2.py) also challenge the scope, ordered findings, dependency identity and clean replay comparison.

## Limits and review

The typed inventory, selected revisions, Rust module binding in the driver, source interpretation, shared primitives, kernel, build environment and host remain trusted. Proofs cover the interpreted units. The Rust executions are differential tests. There is no general crate resolution, compiler theorem, persistent cache or release decision. The shared worker and bridge edits change checker identities. Review new plans and follow the [migration procedure](0010-local-trust.md#migration-and-evaluation) before policy-bound reuse. Independent review remains required.
