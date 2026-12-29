# 0011 · Check the admission rules

A kernel can check a theorem while the application accepts it for the wrong target. J1 models how checked findings determine the outcome under the [admission contract](../admission.md#3-decision-procedure). J2 connects the model to the full content references in the metadata. A development-only [Lean model](../../lean/Admission.lean) evaluates typed findings. The public commands continue to use the existing [Python evaluator](../../tools/evidence.py) and [local trust policy](0010-local-trust.md). The model has no authority to admit a request.

## What the proofs establish

Fix a consumer request, its independently required goals, eligible checker identities, revocations and fresh kernel findings. The statements below quantify over finite typed inputs. The arithmetic examples supply test cases, with no restriction to two functions or six claims in the proofs.

| Lean result | Consequence |
| --- | --- |
| `precedence`, `acceptance` | The first applicable outcome wins in the order invalid, refuted, unsupported, inconclusive, accepted. Acceptance requires both valid inputs and complete success. |
| `aligned`, `coverage` | The target and claim lists are nonempty and duplicate-free. Every target has every requested claim. Goals match the required statements, assumptions and dependencies. |
| `referenceBinding`, `requiredGoal`, `checkedCandidate` | The six reported links match three consumer references. Every accepted goal belongs to the required plan. Each submitted candidate has a matching checked observation with the same checker, payload and origin. |
| `evidenceBound`, `allEligible`, `noConflict` | Each row has a checked proof. Its findings line up with the submitted candidates. Every candidate uses an approved checker and neither the checker nor payload is revoked. A counterexample excludes acceptance. |
| `premise`, `transitive`, `acyclic` | Every declared prerequisite has a proved row on the same target. Along every nonempty dependency path the rank strictly decreases, ruling out cycles. The endpoint is itself subject to the evidence checks. |

The rank is the position of a claim in a proposed dependency order. A bad ordering can withhold acceptance. The model checks descent on each dependency, so supplying an order cannot make a cycle valid. The [Lean test driver](../../lean/AdmissionTests.lean) audits the transitive axioms of the named theorems, allowing only the existing `propext` policy.

## J2 reference binding

A graph can have a correct digest in a decision and an incorrect declared length. On the complete six-goal fixture, increasing the length by one byte leaves the digest untouched. Python rejects the stale link. The original adapter discarded the length, so Lean saw the same input twice.

The [adapter](../../tools/assurance.py) now carries the kind, revision, byte count and digest of each [content reference](../evidence-format.md#content-references) used in the comparison. The adapter preserves digest equality by assigning each distinct digest its own number within a case. It retains the other fields literally. The consumer computes one reference per request, graph and bundle. Lean checks the request reference in three places, the graph reference in two and the bundle reference in the decision. Checker approval compares full references. Revocation continues to match digests, so a length change cannot lift a denial.

For each of the six links the corpus changes one field at a time. It recomputes references to the changed record downstream. Wrong kinds and revisions fail schema validation. Wrong lengths and digests fail link comparison. The [regressions](../../tests/test_assurance.py) check that exactly one field on one edge differs after projection.

Twenty further controls start from a complete typed batch. They change a statement, checker approval or one of the three references in a simulated checker observation, leaving the other side of the comparison fixed. These controls test Lean alone. The metadata findings contain positional outcomes and cannot independently attest to what a kernel checked. Matching the origin reference also leaves authentication of the origin to the consumer.

## Comparing implementations

Run `make design` for the Python corpus and adapter tests. Run `make check` with the [pinned tools](../engineering.md#offline-build) for the formal proofs, axiom audit and executable comparison. Look for the J1 comparison count and the separate J2 substitution count before the Rust corpus results.

The [adapter](../../tools/assurance.py) starts from the [four published records](../../contracts/vectors/README.md). It reconstructs expected links from canonical bytes and obtains required dependencies from the registry. It assigns equal identifiers the same natural number within each case. The [adapter tests](../../tests/test_assurance.py) check that the assignment preserves both equality and inequality. The Lean program receives the typed inputs without the expected verdict.

The corpus covers every subset of the six R0 goals, failure mixtures, M0 without a source bridge, complementary targets, a removed root, a cycle, changed assumptions, stale links and revoked evidence. In each internal link mutation the adapter recomputes all downstream references. The revocation controls exercise the local eligibility check without placing an error flag in the Lean input.

Compare the disposition, global issues and per-row reason sets on completed decisions. A structural rejection in Python produces no decision. For these cases the harness compares only refusal against the model's invalid verdict. This normalization is confined to the harness. The driver numbers the cases without sending their names or expected verdicts to Lean. A mismatch, repeated case number, reordered result or incomplete output fails the build.

## Remaining trust

The proof assumes that the consumer chose the right subject, target configurations, registry, mandatory bridge, assumptions and statements. It treats the checker and payload identifiers as opaque and assumes that the supplied outcomes came from checking those candidates. In particular, a fabricated `CHECKED` input cannot serve as a proof in public replay.

The byte decoder, identity computation and symbol assignment, positional pairing, resource checks, mapping of issues to flags, freshness checks and Python implementation remain outside the refinement proof. Both sides share some inputs and the tests use simulated outcomes. An independent kernel and a proof connecting the decoder and executable checker to this model remain future work. The build driver is part of the existing checker identity, so review new plans and [migrate prior evidence](0010-local-trust.md#migration-and-evaluation) before policy-bound use.
