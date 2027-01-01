# Qualification and operations

A release qualifies a specific combination of verification profile, checker, toolchain, environment and target. The published support matrix records those combinations. None has qualified yet.

The [roadmap](../ROADMAP.md#first-release) assigns the checks below to release stages. The [admission contract](admission.md) defines how the checker uses a qualification decision.

## 1. Maturity and release evidence

| State | Permitted use | Evidence needed to advance |
| --- | --- | --- |
| Design | Review and test the proposed contract. | Reviewed semantics, falsifiable claims, example and rejection cases. |
| Experimental | Evaluate a prototype on a fixed corpus. | Replayable claims, disclosed trust base, known gaps, positive and adverse tests. |
| Candidate | Run alongside an existing release process without authority. | Two independent clean environments reproduce decisions, version compatibility established, threat review complete. |
| Qualified | Enforce decisions within one published support matrix. | All applicable gates below passed, independent review recorded, operating limits and recovery procedure tested. |
| Suspended or retired | Historical inspection and migration only. | Requalification for a new revision before admitting new releases. |

For Q01, [compare the two reports](decisions/0043-reproduction.md) using the reviewed reference pins. Check host independence and execution separately.

[The offline `qualify` command](decisions/0008-offline-interface.md) and `make docs` check the same case and gate tables. Keep each table in one block with the reviewed names in order and every field filled in. If the inventory is incomplete or ambiguous, the command withholds the report. A complete inventory still leaves all gates pending.

Use the [coverage comparison](decisions/0028-release-coverage.md) to identify missing or conflicting observations before review. Verify the actual results and evidence independently, even if the comparison finds no gaps.

A proposed release record identifies the exact commit and built components, tool pins, platform, claim set, assumptions, reviewed exceptions outside the claim, tested configurations, evidence references, limitations and approver. The reviewer must be independent of the author of the change under review. Never grant a waiver that relabels an unproved mandatory claim as proved.

## 2. Adversarial qualification matrix

Run these cases on every relevant profile and store the input, expected outcome, actual outcome, checker identity and reproduction command. A case can be out of scope only with a reviewed reason. Preserve minimized regressions.

| Case | Mutation or experiment | Required observation |
| --- | --- | --- |
| Q01 | Rebuild and replay a valid fixture on two clean hosts with the same policy. | Same semantic decision, statement identities and trust report. |
| Q02 | Remove one required root from a purportedly complete plan. | Invalid plan. A declared open goal is inconclusive. |
| Q03 | Swap a theorem for a weaker one, retain its name, or import an unapproved axiom. | Invalid evidence, including through transitive imports. |
| Q04 | Inject a contradictory precondition or remove a mandatory input class. | Specification gate refuses promotion. |
| Q05 | Change source, flags, dependency, target or generated input and reuse old evidence. | Subject mismatch. Unchanged, separately scoped dependencies may be reused. |
| Q06 | Introduce an unsupported operation or unresolved call. | Unsupported with a source location and the missing rule. |
| Q07 | Exhaust CPU, memory, disk or time, cancel, interrupt a write or kill a worker. | No new acceptance. Restart sees an intact prior record or no committed result. |
| Q08 | Supply malformed objects, duplicate fields, cycles, oversized expansions or unknown critical revisions. | Bounded failure with no worker code execution in the checker. |
| Q09 | Substitute a successful bounded run, log, cached verdict or signature for a proof. | No proof-carrying admission. |
| Q10 | Insert an open bridge or reverse a refinement direction. | Missing link remains inconclusive. Incorrect evidence is invalid. |
| Q11 | Replay an authentic counterexample, then pair it with a conflicting checked theorem. | Refuted alone. Invalid and quarantined together. |
| Q12 | Revoke a tool, expire trust data or change environmental assumptions after a successful decision. | New admission withheld, historical result preserved with its original scope. |
| Q13 | Retry with empty caches, disabled network, reordered workers and a clean user account. | No hidden dependencies. Completed semantic decisions agree. |
| Q14 | Change one premise in a shared dependency graph. Compare [incremental replay](../ROADMAP.md#selective-replay) with full replay. | All affected dependents rechecked, no divergence. |
| Q15 | Exercise representative independent consumers with all optional adapters removed. | Local replay interoperates without vendor or sibling services. |
| Q16 | Migrate an older bundle, roll back a checker and restore from backup. | Original bytes remain readable, current policy and revocations remain authoritative. |
| Q17 | Combine partial proofs for two targets that cover every claim label only when pooled. | No combined acceptance. A complete single target can be reported only within its own scope. |
| Q18 | Replace worker output with a new contract, new policy, narrowed domain or an unapproved lemma. | No change to the consumer's request. Unauthorized substitutions cannot pass. |
| Q19 | Exhaust a shared retry budget, restart a producer and resubmit an unchanged complete bundle offline. | Retries cannot reset the budget. The prior search failure cannot block independent replay of complete evidence. |
| Q20 | Change the artifact, action or trust epoch after the decision but before use. | Withhold the action until revalidation under the current request. |
| Q21 | Supply an empty source behavior relation, reverse parameter bindings or omit the termination premise. | No source acceptance even when the model theorem holds. |

Add feature-specific suites. For concurrency validate litmus tests against the chosen memory model, cancellation, contention and progress assumptions. For persistence cover each durable boundary, recovery during recovery and repeated failures. For devices cover launch configurations, divergent control flow and invalid resource lifetimes. For binary profiles perturb linking, relocation, target features and the final loaded image. Tests exercise implementations and help identify faulty specifications. The proof obligations remain separate.

## 3. Isolation and supply chain

Assume source trees, Cargo builds, procedural macros, proof tactics, model suggestions, remote workers and candidate archives may be untrusted. Keep intake data read-only. Run producers with ephemeral output, a restricted environment, network off by default, no release secrets and enforced process, memory, time, storage and output quotas. Separate producer and checker identities. Disable optional remote execution if isolation is unavailable. Never auto-execute a checker supplied inside a bundle.

Pin compiler, standard library, proof assistant, libraries and checker builds. Inventory transitive dependencies and their licenses. Record build provenance, package inventory, reproducibility differences, approved distribution origins and the local policy protecting trust roots. Verify release origin and integrity before installation. Keep original proof objects available for independent replay. A recovered installation must use a current authorized trust snapshot.

For hosted deployments isolate tenants, queues, object namespaces and credentials. Authenticate requests and authorize retrieval as well as submission. Do not let shared cache hits disclose private artifact existence. Redact source, proof arguments, paths and counterexamples from ordinary logs. Publish retention, deletion and backup policies before accepting private workloads. Hosted deployment remains optional.

## 4. Reliability and performance

Use a bounded queue with admission limits, per-job budgets, cancellation, backpressure and idempotent retries. Stage untrusted output separately from committed evidence. Validate the complete manifest before atomic publication. On restart discard partial writes, resume only from validated objects and re-evaluate current policy. Concurrent writers must never overwrite a different artifact under an existing identity. Garbage collection traces live manifests, protects active replays and respects retention.

Define resources per supported profile before candidate benchmarking. Include a minimum supported machine, a typical developer machine and a throughput or stress environment. Include small, medium and worst supported graphs, a pathological rejected case and a change to a shared premise. Measure cold and warm search separately from replay. Record raw runs, repetitions, CPU, memory, storage, tool versions, parallelism and a reproducible workload seed.

| Release gate | Required evidence |
| --- | --- |
| Soundness regression | Zero false admissions in the maintained negative corpus. No unexplained checker disagreement or unresolved soundness incident. |
| Coverage | All mandatory claims, bridges and assumptions accounted for. No silent skip or unclassified reachable construct. |
| Repeatability | All completed clean replays agree. Incremental decisions equal full decisions for every qualification mutation. |
| Containment | Every quota and interruption test withholds incomplete results. Resource usage stays within the declared envelope including cleanup allowance. |
| Serviceability | Publish per-profile limits for input size, peak memory, storage, cold replay and p95 replay latency, with a measured baseline and accepted regression budget. Missing budgets block qualification. |
| Recovery | Demonstrate interrupted publication, restoration on a clean host, downgrade refusal and revocation propagation within a declared freshness window. |
| Independence | Reproduce the minimal release from this repository plus its declared tool dependencies. Replay offline without a worker or project account. |

Set numerical budgets from recorded prototypes before measuring a release candidate. Freeze them in the candidate's reviewed policy. A slower proof search can affect usability without changing proof validity. Neither a benchmark nor zero failures in a finite suite establishes general soundness.

## 5. Incident and upgrade procedure

1. Suspend affected checker, profile or tool revisions if false acceptance is suspected. Block fresh admissions and preserve original artifacts, logs and trust snapshots.
2. Trace the reverse dependency graph to identify affected results, caches, releases and consumers. Publish the affected scope and safe handling instructions through the project's release channel.
3. Reproduce the problem independently. Add a minimized fixture. Repair the checker, semantics, mapping or specification and assign new identities.
4. Re-run the applicable qualification matrix and full replay for affected subjects. Reissue decisions only after review. Publish supersession links without editing historical evidence.
5. Restore service with current revocations enforced. Test recovery from an older backup. If the issue remains unresolved, keep the affected profile suspended while unrelated profiles continue under their own trust policies.

Routine upgrades use shadow replay of the previous corpus, explicit review of changed obligations and a reversible deployment. Downgrading a tool cannot downgrade policy. Removal of an obsolete reader requires a documented migration or a preserved offline inspection environment.

## Validation gate identifiers

S4.1 freezes the claims, support matrix and performance budgets before review.
S4.2 binds each Q01–Q21 case and each of the seven gates below to that exact
profile and configuration. Apply the [same evidence requirements](#4-reliability-and-performance)
to each scope. Preserve the documented exceptions procedure. Never combine
partial observations from different configurations.

| Validation gate | Existing record name |
| --- | --- |
| V1 | Soundness regression |
| V2 | Coverage |
| V3 | Repeatability |
| V4 | Containment |
| V5 | Serviceability |
| V6 | Recovery |
| V7 | Independence |

Record the identifier with the gate name in the **human review**. Retain
the exact name alone in v1 [coverage records](decisions/0028-release-coverage.md)
and [release snapshots](decisions/0104-release-gate-snapshot.md). For example,
V6 identifies Recovery and does not change the schema version. The
[identifier index](../STATUS.md#identifier-index) maps each reference to
its existing requirement. A name, gate ID, observation, successful local
comparison or review alone cannot qualify a release.

S4.3 exercises installation, migration, rollback and recovery for the same
support matrix and publishes its operating procedures and evidence.
S4.4 records scoped authorization and maintenance, including the conditions
for suspension. Retain the original inventory, checker, policy, environment,
claim set and target pins with each historical observation. The inventory
covers this entire document and the case owners. A change to either requires
fresh evidence. Replay a historical record with its own archived inputs.
Do not reuse that decision in a new scope.
