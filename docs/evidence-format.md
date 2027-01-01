# Evidence metadata v1

**S0.2 · Draft for arithmetic/v1.** This is a format for exchanging one evaluation of one entry point. It has no deployment mode. Its [JSON Schema](../contracts/evidence-v1.schema.json) describes record shapes. The byte, reference and cross-record rules below are also mandatory. A well-formed bundle can contain no proofs at all.

Consider a request to check `remaining` at source scope. The consumer derives six obligations for each target, including the source mapping B. A worker with only the five model proofs sends an empty candidate list for B. The result stays open. If the worker removes the B row, the bundle is malformed. Replacing the graph as well cannot hide the omission because the consumer reconstructs it.

The lowercase `v1` identifies this format. Historical comments in the Lean record, reference and closure checks use “V1” for the same version. Only a validation gate reference uses V1 for soundness regression. Keep the [test vectors](../contracts/vectors/README.md) byte for byte. Roadmap labels add no fields to these records.

## Bytes and limits

Each metadata record is a single JSON object encoded in UTF-8 followed by exactly one LF byte. The LF counts toward the length and digest. No BOM, other whitespace outside strings, trailing value or compression is allowed. Apply the same encoding to the whole record, never independently frame its children.

- Sort object keys by ascending ASCII bytes. Reject duplicate keys before constructing a map. Omit absent optional fields. Use compact commas and colons.
- Strings contain printable ASCII (0x20 through 0x7e). Escape only double quote and backslash, each with a single backslash. This restriction applies to metadata. External objects such as source files retain **all** original bytes.
- Integers are unsigned decimal with no leading zero except `0`, at most 16,777,216. No exponent, fraction, signed zero, boolean or null. Arrays preserve their specified order. Reject noncanonical input instead of silently repairing it.
- Require the exact field set, types, discriminants and revisions in the schema. All fields are critical. Unknown or malformed metadata is `INVALID`. A recognized, well-formed request that requires unsupported semantics is `UNSUPPORTED`.

| Limit | Inclusive ceiling |
| --- | ---: |
| Single metadata record including LF | 1,048,576 bytes |
| Simultaneously open objects and arrays, root counts as one | 12 |
| Single decoded key or string | 128 bytes |
| Targets per request | 16 |
| Nodes, submissions or findings per record | 96 each |
| Candidates per submission | 8 |
| Single referenced object | 16,777,216 bytes |
| Distinct objects reachable from a decision, including the decision | 4,096 |
| Total of their byte lengths | 67,108,864 bytes |

These are protocol ceilings for the draft. Count before allocation or descent. Start with the actual bytes of the four records. Add each distinct external object once, even when several nodes share it. Account for any transitive references when decoding those objects. Check the declared lengths before opening payloads, then verify the lengths against the bytes. Reject two different lengths for the same kind, revision and digest. Repeated references still count toward each enclosing array limit. Reject cycles, undeclared objects, mismatched lengths and values outside the format. A lower local replay budget may leave a valid job `INCONCLUSIVE`. Qualification still requires measured resource limits.

## Content references

A reference has four fields, `kind`, `revision`, `bytes` and `sha256`. The field name `sha256` fixes the algorithm. Its value is 64 lowercase hex digits. Hash the following concatenation, where `0x00` denotes one zero byte and the header strings are ASCII.

```text
"linura-verify" || 0x00 || kind || 0x00 || decimal(revision) || 0x00 ||
decimal(bytes) || 0x00 || exact object bytes
```

Lengths are positive. Both decimal fields use the integer rule above. Each reference's kind must equal its field name, except that `payload` takes `proof` or `witness`. Revision 1 identifies the envelope or object role. A referenced object's own profile, semantics, policy epoch and tool versions remain part of its bytes. A new revision of any input changes its identity.

Resolve by the full reference against immutable local bytes. Verify kind, length and digest before interpretation. Reject conflicting bindings. References are never paths, URLs, commands or permission to fetch data. A required object that cannot be obtained locally leaves replay incomplete. A digest mismatch is invalid. The checker must independently approve each input and the codec of each object it consumes. This draft leaves payload codecs open pending [clean replay experiments](../ROADMAP.md#first-release).

## Record relationships

The consumer creates the request and graph. The producer supplies only the candidate bundle and its evidence objects. The consumer constructs the decision. Every link below is a full content reference. Compare against the independently obtained object even if all links inside the submission agree.

| Record | Required interpretation |
| --- | --- |
| `request` | `evaluate` in `experimental` mode for one `entry`. Bind the model, contract, semantics, local policy and trust snapshot. R0 additionally binds source and mapping. M0 forbids both. Each target names one configuration with its effective build inputs, flags, dependencies, toolchain and environment as applicable. For time-sensitive evaluations the local trust snapshot fixes the evaluation time and validity rules. |
| `graph` | Bind the request and the coverage inventory for all ten layers, including the basis for each exclusion. Reconstruct every node's typed statement, assumptions and direct dependencies from the consumer's inputs. |
| `bundle` | Bind the request and graph. Each submission lists zero or more candidate payloads, their origin records and the checker builds they require. The local trust snapshot controls checker selection. A candidate carries no verdict. |
| `decision` | Bind the request, graph, bundle and consumer audit record. Include a finding for every node, global issues and the derived disposition. The audit holds the checker and dependency inventory, observed bounds, trust assumptions, open premises, validated object identities, diagnostic locations and offline replay instructions. Use zero-based, half-open byte spans for source locations. |

Sort targets by unique target name. For each target derive the [registry](../contracts/claims.json) closure for the selected profile. Every claim is a mandatory root. D, E, F, S and T use M0 assumptions. B uses the combined M0 and R0 assumptions. `requires` lists direct prerequisite labels within that target. The B statement binds the direction from the exact source to its model and the [observations to preserve](first-profile.md#source-correspondence).

Order nodes, submissions and findings by `(target, claim)`. Each list must contain exactly the derived keys once. A key is local to this graph. The request, target configuration and statement identify the actual obligation. A proof about another target cannot fill a gap. Sort all name and reason lists in strictly increasing ASCII order. Sort candidates by `(payload.kind, payload.sha256)` with no repeated key in a submission. Preserve distinct proof and counterexample candidates for the same claim.

## Reporting

Only a completed replay produces a decision. For each finding, `outcomes` contains one terminal result per candidate in submission order. This is a positional array. Never sort or deduplicate it. A proof and a witness for the same obligation require two results even if the proof passed first. Missing, extra or incompatible results invalidate the report.

| Candidate | Permitted terminal results |
| --- | --- |
| `proof` | `CHECKED` after replay with all prerequisites discharged, or one of the failures below |
| `witness` | `COUNTEREXAMPLE` after independent validation against the same claim, or one of the failures below |
| Either kind | `INVALID_EVIDENCE`, `UNSUPPORTED_FEATURE`, `TIMEOUT` or `UNRESOLVED_PREMISE` |

For a failed candidate, use the first applicable failure in the table’s last row. Preserve all additional diagnostics in the audit. Unresolved prerequisites include an unavailable proof object. A failed proof attempt cannot produce `COUNTEREXAMPLE`.

Derive `reasons` as the sorted set of outcomes with two rules.

1. When `outcomes` is empty, the sole reason is `MISSING_BRIDGE` for B or `OPEN_GOAL` for every other claim.
2. When both `CHECKED` and `COUNTEREXAMPLE` occur, add `PROOF_AND_REFUTATION` and quarantine the conflict.

For example, a proof that passes and a witness that times out give `["CHECKED","TIMEOUT"]`. The witness remains unresolved, so the request cannot pass. Never trust a summary that omits a failure. Global `issues` apply independently of these claim results.

Apply the [admission precedence](admission.md#3-decision-procedure) from top to bottom across all targets and global issues. The first applicable row determines the disposition and proposed process status.

| Disposition | Status | Trigger |
| --- | ---: | --- |
| `INVALID` | 2 | `INVALID_EVIDENCE`, `PROOF_AND_REFUTATION`, `POLICY_VIOLATION` or `REVOKED_CHECKER` |
| `REFUTED` | 3 | `COUNTEREXAMPLE` |
| `UNSUPPORTED` | 4 | `UNSUPPORTED_FEATURE` or `UNSUPPORTED_SCOPE` |
| `INCONCLUSIVE` | 5 | `OPEN_GOAL`, `MISSING_BRIDGE`, `TIMEOUT`, `UNRESOLVED_PREMISE` or `STALE_TRUST` |
| `ACCEPTED` | 0 | Every mandatory finding is exactly `CHECKED` and no global issue remains. |

When malformed intake prevents construction of a complete decision, report an input error with status 2 and no decision. For an unavailable prerequisite or unsupported scope detected before planning, report 5 or 4 respectively without fabricating a graph. An interrupted run, output failure or internal error uses status 1 when possible. Require both a successful process and a matching, complete decision from a trusted replay. Unknown statuses, inconsistent reasons, a missing audit or a copied decision never grant authority. Status zero in this draft would cover only the requested experiment.

The [design decision](decisions/0003-evidence.md) explains the encoding restrictions. The [offline interface](decisions/0008-offline-interface.md#process-and-data-boundaries) uses this mapping for experimental replay. Planning and inspection have separate meanings for a zero exit. The repository test command reports only whether its tests passed.

## Byte vectors

The four [single-line test vectors](../contracts/vectors/README.md) below form one R0 experiment for `remaining`. All six goals are open. The digests include the reference header. Hashing the files alone gives different values.

| Record | Bytes | Framed SHA-256 |
| --- | ---: | --- |
| [Request](../contracts/vectors/v1/request.json) | 1176 | `2d82027aecc0ffa597b4eb9a41f9da6e9d0a391b81f20802d505f53e5d527ec4` |
| [Graph](../contracts/vectors/v1/graph.json) | 1644 | `bd76322721f6d89481d5d15aac7559b693f206e0d60783dd39f6149d74a234a2` |
| [Bundle](../contracts/vectors/v1/bundle.json) | 575 | `23d216078550f389a20050cc5f6477de10733550faadf56e58da2cc7757d8c09` |
| [Decision](../contracts/vectors/v1/decision.json) | 1005 | `04389ad8c1e1a2b3de8c46f6a7c7094f3d9f21131540250baccd3e8258f380c0` |

To reproduce a referenced object outside these four files, use the ASCII bytes `sample/<kind>/<label>` followed by LF. The label is the claim letter for a statement and empty otherwise. Keep the last slash even when the label is empty. These small objects test identity only. They contain no working tools, approved policy or theorem.

Run [the conformance tests](../tests/test_evidence.py) with `make test`. They compare two encoders, recompute the links and exercise malformed inputs and simulated findings. The [shared reader](../tools/evidence.py) handles the schema keywords used here. The [source experiment](decisions/0007-source-decisions.md) builds and checks these records locally after proof replay. It counts declared bytes for the visible inventory. Portable import, external object resolution, transitive dependency checks for imported objects and storage quotas during I/O remain implementation work.
