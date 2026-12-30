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

The [adapter](../../tools/assurance.py) now carries the kind, revision, byte count and digest of each [content reference](../evidence-format.md#content-references) used in the comparison. The original J2 adapter assigned each distinct digest a number within a case. J3 keeps the literal digest for byte comparison. The consumer computes one reference per request, graph and bundle. Lean checks the request reference in three places, the graph reference in two and the bundle reference in the decision. Checker approval compares full references. Revocation continues to match digests, so a length change cannot lift a denial.

For each of the six links the corpus changes one field at a time. It recomputes references to the changed record downstream. Wrong kinds and revisions fail schema validation. Wrong lengths and digests fail link comparison. The [regressions](../../tests/test_assurance.py) check that exactly one field on one edge differs after projection.

Twenty further controls start from a complete typed batch. They change a statement, checker approval or one of the three references in a simulated checker observation, leaving the other side of the comparison fixed. These controls test Lean alone. The metadata findings contain positional outcomes and cannot independently attest to what a kernel checked. Matching the origin reference also leaves authentication of the origin to the consumer.

## J3 bounded reference decoding

The [Lean decoder](../../lean/Reference.lean) reads one embedded reference from a byte array. The caller identifies the enclosing field. The largest legal encoding is 130 bytes, including an eight-digit size, the 13-character kind `configuration` and a 64-digit digest. The final LF belongs to the enclosing record. Request, graph and bundle links have the smaller [metadata limit](../evidence-format.md#bytes-and-limits). A payload can name either a proof or a witness.

The decoder checks the array size before extracting a candidate. It checks the field role, revision, positive size, size limit and lowercase hex digits, then compares every input byte with the canonical encoding. A candidate extracted from noncanonical text cannot pass by normalizing it.

| Lean result | Consequence |
| --- | --- |
| `decodeSound` | Every successful decode respects the width and field constraints and reproduces the exact input bytes. |
| `malformed` | A slice with no permitted canonical interpretation returns no reference. |
| `wireBinding` | Acceptance requires the J2 verdict and canonical bytes for all six links to the three consumer records. |

The [comparison cases](../../tools/reference_checks.py) replace one reference inside a complete fixture and pass the record to the existing Python decoder. Lean receives the same slice and field role without the expected answer. Cases cover all 18 embedded kinds, both size limits, every proper prefix of a maximum-width reference, all 256 values at a digest position, duplicate fields and noncanonical spellings. A decision has no incoming link in v1.

The admission tests separately compare the typed and byte-checked verdicts. On a complete batch, truncating any link or changing its declared size must leave the typed verdict accepted and make the byte-checked verdict invalid.

## J4 reference completeness

J3 rules out a successful decode of a malformed slice. A decoder that always refused input would also pass that test. J4 proves the converse for the same [v1 reference format](../evidence-format.md#content-references). For a given role and slice, decoding returns a reference exactly when the reference is permitted and its canonical encoding equals the slice.

The [proof](../../lean/Reference.lean) covers every size allowed by the role, both payload kinds and all permitted digests. It derives the 130-byte bound from the field widths. It proves that the bounded decimal reader recovers the size, that the following field starts at the correct offset and that the last 64 digest bytes survive extraction. The [comparison cases](../../tools/reference_checks.py) test both sides of each decimal width change against the Python decoder.

| Lean result | Consequence |
| --- | --- |
| `encodedWidth`, `decodeComplete` | A legal encoding fits the decoder and returns the original reference. No extra size or extraction premise is required. |
| `decodeExact`, `uniqueReference` | For a fixed role, the same bytes cannot encode two distinct legal references. |
| `wireExact` | Byte-checked acceptance is equivalent to typed acceptance together with the six canonical links to the consumer records. |

At J4 the caller supplies slice boundaries and field roles. Uniqueness concerns the encoding of the reference itself. It says nothing about the uniqueness of the object named by a digest. The public checker continues to use Python. Whole-record parsing, digest computation and the memory cost of the test transport remain outside this proof.

## J5 whole-record binding

A caller can supply six correct slices alongside a bundle that contains a different graph link. J4 has no access to that bundle. The [J5 check](../../lean/RecordBinding.lean) takes the complete bytes of the graph, bundle and decision alongside the typed batch and six proposed slices. It reconstructs the three records in [v1 field order](../evidence-format.md#record-relationships) and compares every byte, including the final LF. The layout determines the role and position of each link. The caller supplies no offsets.

The consumer fixes the symbol table, coverage reference and audit reference. A different audit can be valid in isolation and still fail this comparison. The table maps the adapter's numeric identifiers back to names. It admits at most 16 targets, six claim labels and five assumption names in total. The check rejects duplicate strings, unsafe characters and out-of-range row indices. It checks nested reference roles, row and candidate limits, the three record size ceilings and the graph and bundle lengths declared by the consumer.

Only the accepted path has this layout. J1 requires matching keys and one successful outcome for each candidate, with no issues. The encoder uses the goal key in all three records, writes one `CHECKED` per candidate and writes that reason once per finding.

| Lean result | Consequence |
| --- | --- |
| `fixedLayout` | Substituting the consumer's canonical encodings for all six valid slices leaves the rendered records unchanged. |
| `acceptanceExact` | The record check succeeds exactly when the size and context checks pass, the batch is accepted, the six links are canonical and all three records match the consumer-based reconstruction. |
| `uniquePacket` | With the batch and context fixed, two successful checks have identical bytes in every record, even with separately supplied slices. |

The [comparison harness](../../tools/assurance.py) uses the Python decision procedure and canonical encoder. It exercises both profiles, 16 targets with 96 rows, eight candidates in one row, and independent changes to records, slices, trust and names. The open vector must fail the acceptance check without changing its original inconclusive verdict.

This is a check against a supplied typed witness. It assumes a faithful symbol assignment, a consumer-approved plan and fresh observations. J6 adds the request. Schema membership and ordering for the other records, digest computation, decoding arbitrary input into rows and reconstruction of other dispositions remain separate obligations. Equality of accepted record bytes implies no claim about digest uniqueness. The public checker is unchanged.

## J6 request binding

A model-only plan can be internally consistent even when all its links name a source request. The graph, bundle and decision agree, but the plan omits the source bridge. [J6](../../lean/RequestBinding.lean) compares the consumer's request with the named targets and claims in the batch before accepting the four records together.

The consumer supplies the intended entry, profile, content references and target configurations independently of the presented bytes. Lean reconstructs the [v1 request](../evidence-format.md#record-relationships), including the fixed action, mode, revision and final LF. It checks each reference role, the request length, target names and strict target order. M0 excludes source and mapping. R0 requires both. The same symbol table interprets the target, claim and bridge identifiers in the batch and in the J5 rows.

| Lean result | Consequence |
| --- | --- |
| `requestExact` | Success requires and suffices for the request checks, plan agreement, the declared length within the record limit and exact equality with the reconstructed bytes. |
| `allExact`, `uniqueRecords` | Acceptance also requires the J5 conditions. A fixed batch, context and intended request can match only one sequence of four records. |
| `namedCoverage` | Each requested target name paired with each claim of the selected profile has a proved row. R0 includes B for every target. |

The [comparisons](../../tests/test_assurance.py) include both entries under both profiles, same-length substitutions, swapped configurations, missing and extra source fields, duplicate and reordered targets, a unanimous request length error and the missing bridge above. The Python oracle uses the schema and claim registry. Lean receives no expected results. The harness stores identical typed batches and record bytes once. The tests reconstruct every input and the harness checks the record index on every request result.

The theorem assumes that the consumer selected the intended request, statements, configurations, policy and trust snapshot correctly. It establishes coverage by name. J7 adds the identity check for the four records. Proving that a statement implements a particular configuration and verifying the executable decoder remain open. The comparison uses simulated findings and grants no deployment authority.

## J7 record identities

All copies of a request reference can carry the same stale digest. Recompute the graph and bundle references after that change and the six links still agree with one another. J6 can accept those bytes if its input identities contain the same mistake. The [J7 check](../../lean/RecordIdentity.lean) recomputes the request, graph and bundle references using the actual records. It returns a decision reference only after those three comparisons and J6 succeed. There is no additional field in the decision.

The consumer supplies a function from framed bytes to lowercase hexadecimal digest bytes. The [v1 header](../evidence-format.md#content-references) includes the record kind, revision 1 and decimal length. The record follows the last zero byte in full, including its final LF. A missing or malformed digest cannot produce a reference. Framing operates on bytes and can identify malformed records. The J6 check still governs the accepted layout.

| Lean result | Consequence |
| --- | --- |
| `frameExact` | The decimal byte count reads back to the actual length. Splitting at the header length recovers the header and the entire original payload. |
| `identifyExact` | A successful result has the selected kind, revision, actual size and digest of the framed bytes. The input and digest must meet their bounds and byte rules. |
| `checkExact` | A result requires J6 acceptance, three matching reconstructed references and a successful identification of the decision. Those conditions also suffice. |
| `derivedLinks` | Every one of the six observed links agrees with the reference constructed from its record. |

The [development adapter](../../tools/identity_checks.py) uses Python's SHA-256 implementation to supply answers for a finite set of exact byte strings. Lean looks up the entire frame, including its payload. An unknown frame has no answer. The harness compares computed references against the existing Python constructor. Tests include the published vectors, binary data under all four kinds, decimal transitions and stale digests repeated at every occurrence with downstream identities repaired.

The proofs quantify over the supplied function. They establish how the checker uses it. SHA-256 implementation correctness, the adapter and its inputs remain trusted. No proof assumes that equal digests imply equal bytes. External object resolution, origin authentication and the public Python implementation remain outside this proof.

## J8 direct object resolution

A bundle can name a proof correctly even if the local copy has changed. The four metadata records still pass J7. [J8](../../lean/ObjectResolution.lean) checks the local copy against the reference before returning the decision identity.

The consumer supplies an inventory for one evaluation. J8 derives the required references from the J5 and J6 inputs. These include the request inputs and target configurations, graph coverage and statements, every candidate's checker, origin and payload, and the decision audit. Unused entries in the consumer's trust policy do not create obligations. Several claims may use the same checker. Its bytes count once.

| Result | Guarantee |
| --- | --- |
| `checkExact` | A decision reference is returned exactly when J7 returns it and the direct inventory passes. |
| `resolved` | Every required reference has a local binding with the full reference, exact length and digest computed over the v1 frame. |
| `declared` | Every supplied binding is required and passes the byte checks. |

The `uniqueBinding` theorem shows that any two bindings with the same key in a passing snapshot are equal. This claim is local to one snapshot. The inventory key omits length so two declarations with the same kind, revision and digest cannot hide a length conflict. The [v1 limits](../evidence-format.md#bytes-and-limits) include the four records and the actual sizes of the distinct external objects. A missing object and an invalid one both withhold the reference. Assigning a failure disposition remains separate work.

The [Python comparison](../../tools/object_checks.py) walks decoded records independently of the typed projection. It tests missing and changed objects, extra bindings, repeated uses, reordered inputs and multi-target requests. The Lean driver also checks conflicting lengths under a constant test digest.

The proof covers an in-memory snapshot. It assumes the same digest function as J7. It does not authenticate origins, decode payloads, follow transitive dependencies or bound allocations during I/O. A matching object still needs independent approval and replay. Public replay and the wire format are unchanged.

## J9 object dependencies

Two proof objects may both import the same model. Keeping one copy of the model is enough. Dropping one import from the proposed graph is still an error, even if the other import keeps the model reachable.

[J9](../../lean/ObjectClosure.lean) takes the direct J8 references as roots. Each inventory entry proposes a list of dependencies. The checker applies the J8 byte, identity, count and uniqueness checks to the roots and all proposed dependencies together. Only then does it ask the consumer's decoder for the imports of each object, using its kind and exact bytes. The lists must agree, including order and repeated references. A decoder failure withholds the decision. A successful empty list identifies a leaf.

A supplied level must increase strictly along each import. Unrelated objects can share a level and the inventory can arrive in any order. The checker need not trust whoever assigned the levels. Following incoming edges to smaller levels must eventually lead to a root. This rules out disconnected groups that refer only to one another.

| Result | Guarantee |
| --- | --- |
| `checkExact` | J9 returns the J7 decision identity exactly when J7 succeeds and the expanded inventory and certificate pass. |
| `closureExact` | A reference is reachable through the consumer's decoded imports exactly when the inventory contains a matching binding. J8 gives uniqueness within that inventory. |
| `acyclic` | No nonempty chain of decoded imports returns to its starting reference. |

The [development comparison](../../tools/closure_checks.py) uses a separate graph traversal and topological sort. It replays every J8 case with empty import lists and tests shared dependencies, missing answers, hidden imports, cycles and identical binary bytes under different roles.

These are proofs about a supplied decoder and an in-memory snapshot. The consumer still has to qualify each codec, enforce budgets before allocation and check the meaning and provenance of each object. The tests use finite decoder tables. They introduce no public payload format or deployment authority.

## J10 bounded object reads

A valid prefix can hide an oversized object. Reading only the declared length would leave the extra bytes undetected. [J10](../../lean/ObjectReader.lean) requests up to one byte beyond the declaration. A successful read returns exactly the declared length. A read failure, a short file or an extra byte withholds the result.

The plan contains full references and proposed imports. The consumer supplies the reader separately. Preflight checks each of the four records against its own [v1 limit](../evidence-format.md#bytes-and-limits) before summing their actual lengths. An empty or oversized record fails even when the combined size fits. Preflight counts each planned object once and rejects duplicate keys even when the lengths disagree. The checker obtains the entire snapshot before J9 checks identities and decodes imports.

| Result | Guarantee |
| --- | --- |
| `refused` | A failed preflight returns no snapshot for any reader. |
| `acquired` | A complete snapshot preserves the plan in order. Its byte sum equals the declared sum and each binding contains the reader's exact response. |
| `acquiredBudget` | The count and actual byte lengths of the returned objects fit the inventory limits with the four records, independently of J9. |
| `checkExact` | Returning a decision identity requires successful acquisition and J9 acceptance of those entries. Together they suffice. |
| `reachableBytes` | Every reachable reference in a passing snapshot has matching bytes supplied by the consumer. |

The [Linux comparison reader](../../tools/object_reader.py) uses the existing private-directory and regular-file checks. It stops consuming the plan as soon as an entry exceeds the count or byte budget. Each file in the temporary test store is named by its validated v1 digest. The [comparison](../../tools/reader_checks.py) reruns J9 and separately removes, truncates, extends or changes each file in the shared dependency example. The comparison checks file verification separately from the decision so that a later graph rejection cannot hide an early read failure. The [reader tests](../../tests/test_object_reader.py) check inclusive budgets, failure before any open, redirects, special files and interruption.

The model assumes a stable reader that returns the requested prefix up to end of file or reports failure. The file tests assume a stable private directory and trusted parents. The byte bound covers logical reads. It excludes filesystem read-ahead, memory overhead, parsing the plan, time and disk quotas. The operating system and the Python implementation remain trusted. The public store and replay protocol are unchanged.

## J11 statement binding

Swap the bridge statements for two targets, change the typed witness to agree and recompute every downstream reference. Both statement files remain present. All ten earlier checks can succeed on these simulated findings. They assume that the typed requirements already contain the right statement references.

[J11](../../lean/StatementBinding.lean) takes a separate consumer selection. It contains the exact request bytes and an ordered list of target names, claim names, assumptions, direct prerequisites and statement bytes. The checker acquires one snapshot and applies J9 to it. For every row it compares the selected bytes with the binding named by that row's full reference. A statement shared across targets must match each target's independent selection.

| Result | Guarantee |
| --- | --- |
| `boundRow` | Each matching row has a consumer choice with the same names and lists and a binding with the selected bytes. |
| `checkExact` | J11 returns a decision identity exactly when J10 returns it, the request bytes agree and the same snapshot matches the full ordered selection. |
| `namedStatement` | Every requested target and required claim has a proved row whose selected statement bytes came from the reader and passed the identity check. |

The [comparison](../../tools/statement_checks.py) derives the choices from the registry and the request. It reruns the bounded reads and varies the selection separately. The [projection fixtures](../../tools/object_checks.py) use the [R0 planner](0007-source-decisions.md) to construct statements for both entries on two simulated targets. They reverse the bridge direction, replace the functional field with the safety field or swap bridge statements across targets. The expected selection stays fixed for each entry. The test transport shares identical inputs by their complete contents and carries no expected verdicts.

The consumer must still protect the selection and establish that it describes the intended theorem. The model assumes valid kernel findings, a stable reader and a correct dependency decoder. The fixtures use simulated findings and do not add a supported target or change the public checker, evidence format or qualification status.

## J12 statement construction

[J12](0031-statement-construction.md) derives the R0 selection from the request and arithmetic formula. It shares J11's snapshot check and requires the precise contract bytes at the request's contract reference. The proof covers all requested targets under the typed model. The [comparison](../../tools/construction_checks.py) checks the constructed bytes against the actual planner and tests stale contracts that can pass J11.

## J13 object dependency decoding

[J13](0040-object-decoder.md) instantiates J9 and J10 for a development configuration index, I5 source-only implementation descriptors and source leaves. It proves exact decoding and checks each edge against the object's own bytes, including shared uses whose omission would preserve the reachable set. Other roles still depend on the consumer decoder.

## Comparing implementations

Run `make design` for the Python corpus and adapter tests. Run `make check` with the [pinned tools](../engineering.md#offline-build) for the formal proofs, axiom audit and executable comparison. Look for the J1 comparison count, J2 substitutions, J3 reference results, J5 record checks, J6 request checks, J7 identity results, J8 inventory results, J9 dependency results, J10 reads, J11 selections, J12 construction results and J13 decoding and closure results before the Rust corpus results.

The [adapter](../../tools/assurance.py) starts from the [four published records](../../contracts/vectors/README.md). It reconstructs expected links from canonical bytes and obtains required dependencies from the registry. It assigns equal identifiers the same natural number within each case. The [adapter tests](../../tests/test_assurance.py) check that the assignment preserves both equality and inequality. The Lean program receives the typed inputs without the expected verdict.

The corpus covers every subset of the six R0 goals, failure mixtures, M0 without a source bridge, complementary targets, a removed root, a cycle, changed assumptions, stale links and revoked evidence. In each internal link mutation the adapter recomputes all downstream references. The revocation controls exercise the local eligibility check without placing an error flag in the Lean input.

Compare the disposition, global issues and per-row reason sets on completed decisions. A structural rejection in Python produces no decision. For these cases the harness compares only refusal against the model's invalid verdict. This normalization is confined to the harness. The driver numbers the cases without sending their names or expected verdicts to Lean. A mismatch, repeated case number, reordered result or incomplete output fails the build.

## Remaining trust

The proof assumes that the consumer chose the right subject, target configurations, registry, mandatory bridge, assumptions and statements. It treats the checker and payload identifiers as opaque and assumes that the supplied outcomes came from checking those candidates. In particular, a fabricated `CHECKED` input cannot serve as a proof in public replay.

Whole-record decoding, the concrete digest implementation, symbol assignment, positional pairing, resource checks, mapping of issues to flags, freshness checks and Python implementation remain outside the refinement proof. Both sides share some inputs and the tests use simulated outcomes. An independent kernel and a proof connecting the decoder and executable checker to this model remain future work. The build driver is part of the existing checker identity, so review new plans and [migrate prior evidence](0010-local-trust.md#migration-and-evaluation) before policy-bound use.
