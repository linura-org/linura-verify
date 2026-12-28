# 0007 · Plan and replay one decision per Rust function

[S2.3](../../ROADMAP.md#first-release) asks whether a consumer can change a requirement and see what must be proved. The experiment uses the two [reviewed source files](0006-source-correspondence.md) and the [v1 metadata format](../evidence-format.md). Both files share a packet. Each gets its own request, graph, bundle, audit and decision.

## Try a contract change

Use a disposable copy of a [prepared checkout](../../CONTRIBUTING.md#local-checks). Run the commands offline.

```sh
make plan-source
make proofs
make verify-source
```

The first command uses the pinned Rust front end. It needs neither a saved packet nor an installed Lean compiler. Find the six obligations for `remaining` and its required results. The last command checks the saved packet, including the source correspondence. Look for the experimental R0 disposition for each function.

In [source-cases.json](../../contracts/source-cases.json), insert `[1, 1, 0]` before `[5, 2, 3]` in the `remaining` list. Run `make plan-source` and `make verify-source` again. The F statement now includes the equal-balance case. Its contract, request and graph references change. The same packet can still prove the universal formula after fresh replay. Change that row to `[1, 1, 1]` and repeat. Planning can describe this requirement, but the kernel rejects the equation. The command fails and publishes no source decisions. Discard the edited copy after the exercise. The full build also changes a required result in a temporary checkout. It checks that the plan changed, the same proof packet failed at the clause check and no source decision escaped.

Each row contains two inputs and their required result in that order. Use one to sixteen rows per function, sorted by unique input pair. All three values must be integers between 0 and 255. Revision 1 allows 4,096 bytes for the whole file. Review changes separately from proof repairs. Cases supplement the universal formula over every byte pair. They cannot replace the formula, restrict the domain or change the mandatory witnesses.

## From a requirement to a finding

The [planner](../../tools/source_decision.py) uses the consumer's [registry](../../contracts/claims.json), model, case file, exact source, binding map, toolchain and configuration. The target is `x86_64-unknown-linux-gnu`. The shared subject includes both units, both contracts and the replay code. A change to either unit conservatively invalidates both requests. The proof packet has its own identity so an alternate proof can be checked against the same plan.

The [restricted consumer](../../lean/SourceReplay.lean) checks a separate `R0.Verified` theorem for each unit. It also checks each equation `spec x y = z` by definitional equality with no axioms. The theorem's `returns` field connects the same specification to source execution. For each row the kernel must reject an altered result. The kernel also rejects a model proof alone at source scope.

| Obligation | Projection of the checked theorem |
| --- | --- |
| D | `model.domain` covers the byte square and both guard outcomes. |
| T | `model.total` establishes one outcome per input. |
| S | `model.safe` rules out arithmetic faults. |
| F | `model.functional` establishes the formula. The checked equations constrain its required values. |
| E | `model.effectFree` covers the full expression tree. |
| B | `mapping` establishes source progress and preservation from source to model. |

All six submissions identify the same packet because the consumer derives the conjunction from that packet and the local mapping. The consumer reconstructs both plans from fresh replay inputs, compares them with the original plans and checks the cross-record links and disposition. It withholds the entire pair on any mismatch. The [regressions](../../tests/test_source_decision.py) exercise omitted nodes, substituted cases, changed flags and stale or mixed targets.

## Reading the output

| Log prefix | Contents |
| --- | --- |
| `R0 plan` | Request, graph and statement descriptions for each entry. Planning cannot establish a claim. |
| `R0 correspondence` | Shared subject, packet digest, compiler settings, source maps, checked roots, clauses and axioms. |
| `R0 evaluations` | Per-entry bundle metadata, audit and decision following successful replay of both units. |

These are diagnostic JSON objects in the build log. Individual metadata records are encoded canonically for checking and hashing. The log is neither a transport format nor an input to replay. A copied result cannot authorize another run. Require a completed command and fresh evidence. An incomplete run has no source decision, even if earlier log lines show a successful model check.

The consumer now also trusts the local metadata code, schema, registry, case decoder and mapping of theorem projections to claim labels. The [existing assumptions](0006-source-correspondence.md#trust-and-limits) still apply. Only experimental evaluation of the two reviewed examples is supported. The [offline interface](0008-offline-interface.md) exposes these decisions separately from the build log. Arbitrary formulas, portable bundle import, qualified trust snapshots and deployment authority remain outside this step.
