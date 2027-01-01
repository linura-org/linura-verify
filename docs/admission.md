# Admission and replay contract

Draft revision 0

The checker must reach a decision using the submitted evidence and the consumer’s own inputs. Replay must work without the original worker, its cache or its logs. The [metadata draft](evidence-format.md) defines the four exchange records. The [roadmap](../ROADMAP.md#first-release) covers proof encoding and replay.

The [arithmetic example](first-profile.md#decision-walkthrough) applies these rules to a source verification request.

[J1](decisions/0011-admission-model.md) models admission. [J17](decisions/0068-trust-paths.md) traces trust through individual uses. The [S4.2 evidence review](qualification.md#1-maturity-and-release-evidence) evaluates a separate question about release readiness. A milestone label, a passing test case or a validation gate reference cannot authorize a claim.

## 1. Decision inputs

The consumer provides the expected subject, requested claim set, scope, protected policy and trust snapshot outside the candidate bundle. A bundle can carry copies for comparison. It cannot appoint its own checker, define the minimum policy, authorize new assumptions or name a different target for admission.

| Record | Required information |
| --- | --- |
| Request | Protocol revision, consumer-selected profile and policy revisions, approved contract, entry points, requested scope, action, operating mode, subject identity, target matrix and evaluation time if needed. |
| Subject | Exact bytes or resolvable content references, kind, source tree, effective dependencies, generated inputs, build recipe, flags, features, environment and artifact identities where applicable. |
| Contract | Reviewed requirement IDs, formal statements and domains, semantics revision, assumption IDs, observable effects and progress obligations. |
| Plan | Sorted mandatory roots and transitive obligations, typed edges, [layer coverage](../ARCHITECTURE.md#layer-coverage) and excluded items with checked reasons. Derived independently from the request. |
| Evidence node | Claim ID, subject and semantics, exact proposition, evidence kind, checker and version, dependencies, assumptions, bounds, payload identity and provenance. |
| Bridge | Exact source and destination subjects, relation, observation mapping, premises, direction and proof of preservation for the required property. |
| Trust snapshot | Approved checker identities, dependencies, axiom set, permitted assumptions, revoked artifacts, policy epoch and validity rules. |
| Decision | All input identities, per-claim findings, final disposition, unresolved premises, observed bounds, scope, trusted base, reason codes and replay instructions. |

Bind each decision to the complete request, trust snapshot, derived plan and validated evidence identities. Index obligations by proposition, subject, assumptions, semantics and configuration. A short label such as `F` or `B` is for display only. Check each requested target independently, then require all selected targets to pass. Never pool complementary partial results from different configurations.

Use the [canonical bytes and content references](evidence-format.md#content-references) for metadata. Validate payload bytes before use. Prohibit duplicate identities with different content, ambiguous paths, links escaping the bundle, undeclared inputs, unknown critical fields and implicit network lookups.

Identity includes semantic context. The same theorem text under different definitions may express a different proposition. Bind declarations, imports, universe parameters, axioms, checker configuration and target arithmetic. Signatures can authenticate origins. A checked proof is still required.

## 2. Evidence policy

| Evidence | Permitted inference | Excluded inference |
| --- | --- | --- |
| Kernel-checked theorem | The exact checked proposition under recorded premises and approved axioms. | Correctness of a different implementation or informal intent. |
| Checked certificate | The result covered by the qualified certificate checker and encoding. | Correctness of the tool that produced it. |
| Exhaustive finite check | Property on an explicitly closed domain with checked enumeration, semantics and coverage. | Generalization to larger domains or other execution models. |
| Bounded model checking | Results within stated input, loop, recursion, schedule and memory bounds. | An unbounded theorem without a separate completeness argument. |
| Solver or verifier report | Evidence relative to the declared trusted tools in a profile permitting that dependency. | A replayable kernel proof solely because a tool returned success. |
| Tests, fuzzing, differential checks, runtime traces | Observed behavior and candidate counterexamples. | A universal proof. |
| Validated counterexample | Refutation of the exact claim under its own assumptions and semantics. | Refutation of a wider or different claim without a checked implication. |

A proof-carrying profile requires a replayable proof or an explicitly allowed checked certificate for every mandatory root and bridge. A diagnostic profile may report another tool's findings. Diagnostic results can never be consumed as proof-carrying admissions. The [first profile](first-profile.md) requires kernel replay.

## 3. Decision procedure

The [J1 assurance record](decisions/0011-admission-model.md) identifies which rules have typed proofs, which have differential tests and which remain assumptions.

1. Read local policy and trust data first. Validate supported versions, requested scope, eligibility and resource limits. Reject profile downgrades.
2. Decode the candidate as untrusted data under size, depth and count limits. Resolve the complete required input inventory offline. Recompute every identity and compare it with the independent subject.
3. Reconstruct the required graph from the approved contract, subject and profile. Check coverage for all selected entry points and configurations. Reject empty mandatory sets, missing roots, omitted reachable behavior, unbound imports and circular justification. Reduce recursive reasoning to a separately checked induction theorem.
4. Reconstruct each expected proposition. Check statement equality or an explicit checked implication in the needed direction. Replay the dependency closure in a fresh, pinned checker environment. Audit axioms, definitions and trust dependencies transitively. Compare assumptions against the local allowlist and discharge required caller premises.
5. Verify composition edges, target scope, coverage bounds and any required environmental observations. Validate counterexamples under the same model. Preserve unresolved and contradictory evidence in the report.
6. Derive one disposition using the precedence below. Publish the complete decision atomically only after replay finishes. A crash, partial write, canceled run, unavailable report or unknown output is never success.

| Precedence | Disposition | Meaning | Example reason |
| --- | --- | --- | --- |
| 1 | `INVALID` | Input, policy or evidence integrity failed, or checked evidence conflicts. | `SUBJECT_MISMATCH`, `PROOF_AND_REFUTATION` |
| 2 | `REFUTED` | A validated counterexample violates a required claim. | `POSTCONDITION_FALSE` |
| 3 | `UNSUPPORTED` | A required feature, scope or semantics lacks a qualified interpretation. | `UNMODELED_FFI` |
| 4 | `INCONCLUSIVE` | Evidence, resources, premises or current trust data are insufficient. | `TIMEOUT`, `MISSING_BRIDGE` |
| 5 | `ACCEPTED` | Every required claim and bridge passes for the exact request. | `ALL_REQUIRED_CHECKED` |

Only `ACCEPTED` may enable the corresponding action. Experimental replay can establish a result for evaluation only. A production request requires a currently qualified profile and support matrix. An experimental result cannot authorize deployment.

Preserve all detected reasons even when a higher-priority disposition wins. A malformed or false proof is invalid evidence. It does not establish that the implementation is wrong. A bundle claiming completeness while suppressing a mandatory root is invalid. An explicitly open proof obligation yields an inconclusive decision unless a higher-priority finding applies. A known revoked checker is invalid for admission. An unavailable required revocation snapshot yields an inconclusive decision.

Contradictory checked results for the same proposition require quarantine and a trusted-base investigation. An unconfirmed solver witness is a diagnostic to resolve, never an automatic refutation. If policy requires resolution, the unconfirmed witness leaves an open finding.

### Search, replay and use

A proof attempt is distinct from a submitted bundle. Failure to find a proof within a budget leaves an open goal. Submitting a malformed proof is invalid. A confirmed counterexample is evidence about the exact statement, independent of how much search budget remains.

A consumer must match a decision to the intended action at use time. Verify the current policy and trust epoch, exact artifact, target configuration and any time-sensitive premises again. If a relevant input changed, obtain a fresh decision. Protect the interval to use with the [runtime controls](../ARCHITECTURE.md#runtime-assumptions). A stale receipt cannot authorize an action. A model or source decision never authorizes a binary rollout.

| Change after successful replay | Required behavior |
| --- | --- |
| Worker, prompt or producer removed | Replay the unchanged self-contained evidence under the same policy. |
| Source bytes changed by a repair | Replan. Reject the old bundle for the revised source, even if every sample still agrees. |
| Only one target has a complete proof | Report that scope separately. An open required target leaves the combined request inconclusive. |
| Worker proposes a narrower domain | Preserve the original obligation. A replacement contract needs separate review and a distinct request. |
| Validity window expires | Withhold the action. Recheck the relevant environmental premises before use. |

## 4. Specific replay hazards

- **Wrong theorem.** Reconstruct the expected typed statement from the consumer's inputs. A theorem named after a property, a proof of `True` or a weaker contract does not pass.
- **Hidden assumptions.** Audit the transitive declaration graph for placeholders, proof escapes, unchecked native results and new axioms. Allow only named foundations and separately recorded environmental premises. Never allow a required conclusion as its own premise.
- **Untrusted elaboration.** Treat tactics, compiler plugins, build scripts and macros as executable producer code. Replay exported proof objects against a clean environment with fixed imports. Never load arbitrary worker plugins into the trusted process.
- **Configuration divergence.** Bind the checked expansion and the actual compilation inputs. A debug-only proof, test stub or altered feature set cannot justify a release build.
- **Stale acceptance.** Cache reusable proof objects by their full semantic dependency closure. Re-evaluate policy, revocations and environment on every decision. Invalidate dependent proofs on premise changes. Bucket resource costs separately from semantic results.
- **Mixed trust.** A Lean theorem using a solver result as an axiom inherits that assumption. A result from a second proof system requires a checked bridge or explicit authorization of its kernel and statement mapping.

## 5. Compatibility and reproducibility

Version the protocol, profile, semantics, evidence codecs, toolchain and policy independently. Reject unrecognized mandatory revisions. A reader may ignore only explicitly nonsemantic extensions. Preserve original bytes and decisions during migrations. Any semantic rewrite requires fresh replay and a new decision linked to its predecessor.

Given identical inputs, trust snapshot and a completed replay, require identical semantic results and stable reason ordering. Exclude host timings and worker order from the semantic record. Resource exhaustion may yield inconclusive on a smaller machine. An unfinished run must never reuse an older success. A consumer requiring current trust data supplies a fresh snapshot offline or receives no admission.

The delivery contract must include an exhaustive disposition-to-process-status mapping, stable diagnostic identifiers, location spans and one documented zero-success path. Unknown statuses, failed pipes and truncated output must withhold admission.
