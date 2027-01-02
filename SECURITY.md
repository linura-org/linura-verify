# Security policy

Linura Verify is in design review. There is no supported production release. Reports about the current code and proposed trust boundaries are welcome.

## Private reporting

Use [GitHub private vulnerability reporting](https://github.com/linura-org/linura-verify/security/advisories/new) if available. Otherwise email **security@linura.org** with Linura Verify in the subject. Keep sensitive material out of public issues, pull requests and CI logs.

Include the revision, environment, expected decision, observed decision and the smallest sanitized reproducer you can share. For a suspected soundness failure, identify the statement, affected assumptions and why the evidence should have failed. Remove credentials, proprietary code and customer data.

## Scope and response

Reports of particular interest include false acceptance, cross-target evidence reuse, changes to the approved specification during replay, untrusted code execution, data disclosure and incorrect claims of qualification.

Maintainers should isolate the affected input, suspend reliance on the affected results, identify dependent claims and preserve the evidence privately. Reproduce the failure in isolation. Arrange independent review and a regression case before reinstating affected results. Follow the [incident procedure](docs/qualification.md#5-incident-and-upgrade-procedure) for released profiles.

Repository scripts and editor tasks execute code from the checkout. Review them before running work from an unfamiliar source. Pull request checks use disposable hosted runners with read-only repository permissions. Do not supply release credentials, private evidence, privileged runners or production access to these jobs.

Use the [identifier inventory](ROADMAP.md#identifier-inventory) to locate the affected requirement. Keep exact case, version, original bytes and scope when investigating a report. A validation gate such as V1 (soundness regression) differs from an artifact version such as `v1`. A renamed label cannot restore revoked evidence or authorize an earlier decision on a new revision.

For [I16 independent review](docs/decisions/0091-independent-review.md), the merger checks authenticated evidence for the current full head, including synchronization commits. A PR-supplied job, an author assertion or a stale review cannot satisfy this check. The separately controlled publisher described in that decision remains an enforcement gap.

### Persistence and retry assumptions

The [E6 append retry experiment](docs/decisions/0052-log-retry.md) assumes the application retains its request position. The position provides no caller authentication or protection against store rollback.

The [E7 replica experiment](docs/decisions/0074-replicated-retries.md) assumes one authentic slot assignment and intact initial prefixes. A receiver cannot detect a forged first write from its local state alone. Ordered repair cannot replace an already committed conflicting prefix.

The [E5 prefix recovery model](docs/decisions/0047-prefix-recovery.md) assumes ordered record writes and an atomic commit marker. Do not rely on it to restore trusted state or establish disk durability.

## Experimental proof packets

### Queue scheduling and observations

The [C4 cancellation check](docs/decisions/0064-fifo-cancellation.md) relies on a complete trace of actual turns. Erasing both a turn and its response can disguise execution as withdrawal.

The [C5 model](docs/decisions/0079-queue-publication.md) assumes generation-matched counter reads, no wrap and atomic payload coherence. A matching Rust transcript cannot establish these premises or detect every weakened ordering. Check the reviewed driver digest and retain the separate model controls.

The [C3 queue observation driver](docs/decisions/0063-observed-queue.md) trusts the scheduler and the request timestamps it reconstructs. Its controlled operation turns cannot establish safety under contention.

The [C1 FIFO diagnostic](docs/decisions/0046-fifo-histories.md) uses complete synthetic histories. Never infer trace integrity, implementation safety or progress from a feasible order. Keep the six-call bound in place before factorial search and treat missing or timed-out comparisons as unfinished.

The [C2 FIFO theorem](docs/decisions/0057-bounded-service.md) assumes atomic ticks and an explicit upper bound on the gap between service attempts. Verify scheduling premises independently. A finite trace cannot establish future service or a host deadline.

### Proof search and replay

The [H1 experiment](docs/decisions/0032-frozen-goals.md) accepts only reviewed local adapters. Keep producer declarations in the restricted build directory. Never load a third-party Python worker, use a diagnostic as an admission result or retry outside the restrictions.

For [H2](docs/decisions/0059-loop-repair.md), keep the loop provider and caller contract under consumer control. Limit the isolated script to one writable packet and accept only a pair of proposed parameters. A checked failure concerns one candidate invariant and rank. Never infer a program defect or a proved goal from a search log. Require fresh kernel replay within the shared deadline.

Use `make verify` and `make verify-source` only with [development packets](docs/decisions/0005-model-replay.md) from a reviewed checkout. The [restricted worker](docs/decisions/0005-model-replay.md#isolation-and-disagreements) requires Landlock and libseccomp. The rest of the checkout still executes as the caller. Protect the local quarantine from deletion. Keep the checkout, local model definitions, compiler archive digest and axiom policy under consumer control. Do not install producer modules, plugins or scripts in the consumer environment. Source replay runs the Rust front end outside the restricted Lean worker. Use only the two reviewed R0 files. Keep the registry, schema and [additional required results](docs/decisions/0007-source-decisions.md) under consumer control. Source planning and replay logs include identifiers, byte offsets and case values. Never import a logged decision as evidence. The [offline interface](docs/decisions/0008-offline-interface.md) accepts an explicit packet path under the same trust assumptions. Keep saved reports separate from packets. An internally consistent report can be forged. Keep the [local store and attempt markers](docs/decisions/0009-local-evidence.md) under consumer control. A stored replay must pass a fresh check against current inputs. Keep the quarantine and any active job reservations when cleaning build outputs.

The [J12 development comparison](docs/decisions/0031-statement-construction.md) assumes consumer-controlled requests, arithmetic contracts, digest answers and a stable snapshot. Treat simulated findings and reconstructed statement bytes as test data. Keep the public planner and fresh kernel replay in the trust inventory. Preserve the [reviewed cold selection](docs/decisions/0168-cold-selection.md) outside the checkout. The consumer must reconstruct all source and proof dependencies before executing reviewed modules. Never accept new module paths or flags from the selection file.

The [J13](docs/decisions/0040-object-decoder.md) development profile rejects malformed configurations and mappings even when an unrelated decoder would report no imports. Keep the profile and model under consumer control. Source labels never select filesystem paths. The index covers declared object dependencies only. Continue to verify the source interpretation, findings, other codecs and snapshot integrity separately.

Select the [J14 stack decoder](docs/decisions/0056-image-imports.md) only for I5 image mappings. A decoded artifact reference cannot authorize execution or supply a public v1 role. Verify the image against its subject independently.

The [J15 experiment](docs/decisions/0075-trust-refinement.md) treats the proposed table and proof as untrusted. Keep the worker, J1 rule, case ordering and expected scope under consumer control. The worker can write only the two replay outputs. A matching finite comparison grants no permission to change public admission or its trust policy.

For [policy-bound evaluation](docs/decisions/0010-local-trust.md), protect the active policy directory, operator-selected identities and clock separately from stored evidence. Keep the checkout and toolchain stable during evaluation. Only the consumer may activate policy. Never restore trust from a candidate bundle. Loss or rollback of the trusted host requires independent recovery.

Treat [J17 historical trust paths](docs/decisions/0068-trust-paths.md) as diagnostic. Matching plan and checker references cannot authenticate a supplied policy or establish that its validity window is current. The Q14 byte-bound replacement runs only on disposable clients. [J18 depth checks](docs/decisions/0164-replay-depth.md) include all submitted declarations, even those unreachable from edits. Retain the Python cycle check and review extraction separately. It leaves the approved registry and public replay requirements intact.

The [I13 invalidation experiment](docs/decisions/0092-incremental-invalidation.md) reads pinned Git objects as data. Use a trusted installation, local object database and private state directory. The worker compiles source under resource limits without loading candidate bytecode. A disagreement quarantines this diagnostic and cannot override full verification.

Treat [portable envelopes](docs/decisions/0076-portable-bundle-evolution.md) as untrusted metadata. Retain the original bytes and verify the exact migration against an independently replayed bundle. Never interpret annotation data as a checker selection, payload path, trust snapshot or decision. A transport comparison alone cannot establish proof validity.

### Storage and borrowed views

The [B1 ownership experiment](docs/decisions/0049-owned-buffer.md) runs only the reviewed safe buffer, local driver and deliberate transfer and cleanup faults. Keep the sources under checkout control. Assume normal return and nonpanicking destructors. Drop logs cannot authorize an arbitrary destructor or establish safety on unwind.

The [B3 partial construction experiment](docs/decisions/0069-partial-buffer.md) injects a typed unwind only in its reviewed Rust client. It assumes nonpanicking destructors and models abort without terminating a process. Reject a missing or repeated release even when the ordinary result agrees. Unknown exits and abort supply no cleanup guarantee.

The [B2 buffer checks](docs/decisions/0041-fixed-buffer.md) run only the reviewed pair of Rust files and two local fault variants. Keep the fixture directory and build inputs under consumer control. The model, corpus and address observations give no authority to run another implementation or certify unsafe code.

The [B6 and B7 foreign-call experiment](docs/decisions/0078-buffer-abi.md) relies on a unique unmangled symbol and matching by-value C and Rust declarations. Build only the reviewed pair in fresh directories. The [B7 callback](docs/decisions/0158-buffer-callback.md) requires its own unique symbol and a null or live, exactly typed function pointer from the closed C caller. It must return normally on the calling thread, retain no pointer and reenter only the original read operation. Never link or execute bad layouts or incompatible callback declarations. Trust the bundled compiler and linker, GNU host startup objects, runtime libraries and loader for this diagnostic.

The [A8 and A13 binary field experiment](docs/decisions/0030-length-field.md) compiles and runs the reviewed Rust parser, its test driver and two local decoder variants. Keep these sources and the generated corpus under checkout control. The [prefix caller](docs/decisions/0162-field-demand.md) requires unchanged earlier bytes. Recompute the field after a buffer change. Treat the Lean slice proof and comparisons as experimental. They give no authorization to run an uploaded parser or consume an untrusted proof packet.

The [D6 continuation diagnostic](docs/decisions/0081-sequence-frames.md) counts suspended suffixes. A sufficient budget can still return a parse fault. A smaller budget can mask that fault. Treat capacity exhaustion separately and never infer physical memory limits from the count. The [bounded receiver](docs/decisions/0159-bounded-receiver.md) reports that exhaustion before checking packet validity. Derive payload views only from the current traversal and require an exact packet match before publication. [Check exact record length](docs/decisions/0165-decoder-work.md) against that traversal before allocating decoded packet descriptors. A matching length alone gives no authority.

The [A14 sequence parser](docs/decisions/0055-field-sequences.md) confines each nested read to the declared payload. Keep depth, offsets and error ordering under review. A failed parse may include diagnostic views of enclosing fields. Never treat that prefix as a valid message. For [partial ingestion](docs/decisions/0167-retry-slice.md), retain the original input through the last retry-slice use. The scan cursor points inside the buffer and cannot determine the retry boundary in the offer. Native stack, memory and runtime limits require separate checks.

The [A11 scoped reborrow model](docs/decisions/0082-span-reborrow.md) assumes a single path created through checked transitions. Never substitute owner bounds for the current parent bounds or use flat release to bypass child-first returns.

For the [B2 whole-batch caller](docs/decisions/0163-whole-append.md), check the remaining-space guard and order of writes. A false result alone cannot establish that the buffer is unchanged. Check the subsequent scanner view and retry. The claim assumes exclusive access and normal return. In [A14 frame transfer](docs/decisions/0169-frame-transfer.md), validate only the decoded payload before checking capacity. A refusal must preserve the original input cursor as well as storage.

The [A9 shared view experiment](docs/decisions/0044-shared-views.md) executes two reviewed Rust units and compiles local lifetime controls. Review the owner identity and non-reuse assumptions separately from the native compiler diagnostics. Loan serials have no authorization role.

Use only guarded acquisition for [A10 mutable leases](docs/decisions/0084-mutable-references.md). Direct shared acquisition permits overlap. Keep the in-process issued handles within one history. The [copy caller](docs/decisions/0160-span-copy.md) assumes the sole current owner, both exact grants and normal completion. Partial grants cannot authorize a write. Neither the state digest nor a matching serial can authenticate a handle or authorize an external operation.

The [D5 allocation harness](docs/decisions/0060-buffer-allocation.md) uses an unsafe Rust allocator wrapper only in its diagnostic process. Review delegation to the system allocator, the caller unwind and the safe control edits before running it. Keep third-party code out of the process. A zero count cannot establish safety, allocation freedom on other builds or admission.

The [helper lifetime comparison](docs/decisions/0070-helper-lifetime.md) runs only the reviewed caller and loan implementation with three local controls. Validate schedule completeness and interference assumptions separately. A prior acquisition cannot authorize use after a call. No diagnostic result enforces a lock, credential or reservation.

### Source contracts and composition

The [A1 experiment](docs/decisions/0012-entry-inventory.md) runs only in the full build. Review the typed inventory and every Rust file under `profiles/a1` before running it. The generated Rust harness runs as the caller. The Lean proof producer and replay worker retain separate directories and restricted output files. Never supply third-party source or proof modules to this experiment.

The [A2 experiment](docs/decisions/0015-shared-contracts.md) uses the same isolation and axiom policy. Review the caller and provider files in `profiles/a2`, the versioned interface, and the driver’s Rust import binding. Only reviewed files may enter the native harness. The caller proofs depend on this binding and the source interpretation.

The [J16 proof coverage reports](docs/decisions/0067-proof-coverage.md) depend on trusted local projection rules. Check each observation against its exact role and scope. A matched trust row records the premises of an experimental replay. Never treat it as proof of the host assumptions or a current policy decision.

The [A3 worker](docs/decisions/0016-component-composition.md) additionally checks a top-level source and two model terms. Review `profiles/a3`, the import mapping and the direction of each compatibility proof. The worker uses the same restricted outputs as A2. A local finding alone cannot authorize a system result. The [integration comparison](docs/decisions/0034-incompatible-components.md) binds both exact images. Check that the candidate violation uses a reachable call before drawing any conclusion about the external guarantee.

The [relay worker](docs/decisions/0058-relay-contracts.md) checks three local proof terms and three complete F2 images. Review the slot ordering, selected provider for each call and all permitted continuation outcomes. Even equivalent providers require distinct bindings. Only the reviewed source units and comparison fixture run as Rust.

The [F1 worker](docs/decisions/0017-checked-lowering.md) uses the same restrictions and axiom policy. Review the target semantics, observation relation and renderer. Only the typed program executes in the model. An F1 report cannot authorize a native binary.

### Device and environmental assumptions

The [E1 meter experiment](docs/decisions/0038-meter-traces.md) and [stream receiver](docs/decisions/0050-meter-stream.md) execute reviewed Rust drivers and reset and pending-tag mutations as the caller. Use only the bundled fixtures. Keep separate byte streams isolated and report any pending tag at finalization. The isolated checker accepts proof terms and checks the named device contract. No test report supplies firmware or hardware authority.

The [E3 monitor](docs/decisions/0062-meter-monitor.md) and its previous-tick mutation use synthetic observations in the offline build. Real use would require a trusted monotonic clock, authenticated generation and sequence bindings, and a grant and reply path valid throughout the transition. A caller-supplied tick or flag cannot establish those conditions. The [fragment experiment](docs/decisions/0166-fragment-fence.md) additionally assumes ordered, correctly labeled events. A header grants no authority. A missing or mismatched completion pair withdraws the lease. The model has no persistence across process restarts.

### Lowering and binary interpretation

[F2 call lowering](docs/decisions/0018-call-lowering.md) runs within the A3 worker. Review the table indices, call frames, argument order and revision binding. Only reviewed arithmetic and direct-call syntax enters the typed execution model. The worker reads the staged module as data and checks its exact rendering.

The [F4 worker](docs/decisions/0036-register-machine.md) rechecks the original A1 terms, source and F1 rendering before accepting the exact register image. Review the register limit, skipped instructions, flag lifetimes and trap ordering. The separate Python reader is diagnostic. The theorem covers an abstract machine and provides no loaded image guarantee.

The [F5 worker](docs/decisions/0045-binary-images.md) checks a literal binary image against the same source, stack and register chain. Review byte quotation, endianness, reserved fields, exact consumption and targets in skipped code. Treat the Python encoder as a candidate producer. Only the abstract F4 instructions are modeled. No file is loaded as native code.

The [F6 experiment](docs/decisions/0071-native-leaves.md) treats bounded x86-64 fragments as inert bytes. Review the instruction semantics, call preconditions, protected registers and exact F5 and target bindings. The isolated checker can only write the two existing replay outputs. A result under the modeled convention grants no permission to load or execute a fragment.

The [F7 relocation of an F6 call](docs/decisions/0095-relocated-leaf-use.md) trusts the consumer’s checkout, operand and scope binding, clock, active epoch and contiguous-window observations for an atomic simulation. Keep those inputs independent of candidate links. Never use a diagnostic or earlier observation as permission to map or execute bytes.

### Inspection, scheduling and diagnostic comparisons

The [A4 inspector](docs/decisions/0019-rust-extraction.md) reads a stable, dedicated module directory. Keep the resulting graph and [I9 editor diagnostics](docs/decisions/0083-editor-diagnostics.md) private when module names or document digests are sensitive. Route a diagnostic only to a document already in the selected workspace. Check the revision before display and never open a path from the message. The full build executes only the reviewed A4 fixture. Review the resolver, table decoder, fixed proof constructors, ordered export mapping and staged inputs. The new restricted worker can only write the existing replay outputs.

The [control-flow comparison](docs/decisions/0066-control-flow.md) trusts the Rust extractor and the shared graph renderer. Its typed path theorem alone cannot establish source correspondence or safe ownership.

The [I14 cold scheduler](docs/decisions/0101-cold-consumers.md) trusts the same local build coordinator and Linux process isolation as the diagnostic pool. Keep the compiler archive and staged source stable. Each CLI authenticates its own compiler inputs. A sealed archive is a temporary copy of verified bytes. A worker cannot publish an approval or supply a cached verdict.

The [Q14 replay comparison](docs/q14-parallel-replay.md) trusts the local coordinator, spawned Python process and interprocess channel. Never accept a worker callback or serialized process result from an external producer. Keep the staged compiler outputs stable and private. The isolated kernels may write only their own two replay outputs.

The [call graph experiment](docs/decisions/0035-call-graph-replay.md) runs rustc only on the reviewed `profiles/relay` files and prescribed edits. Keep the table projection and worker selection under consumer control. The isolated worker has the two existing replay outputs. Never reuse its images or observations as authority for another request.

The [X5 specification mutation report](docs/decisions/0065-specification-mutations.md) is diagnostic. Surviving examples and partial searches grant no authority to replace reviewed requirements.

The [paired scalar check](docs/decisions/0048-scalar-pairs.md) compiles only fixed templates from the reviewed checkout. Do not feed generated drivers unreviewed sources.

The [G3 trace experiment](docs/decisions/0072-comparable-execution-traces.md) records digests of the reviewed host executables. They identify the files during the run and say nothing about later loading or other hosts. Treat a caught panic as an undifferentiated fault. Keep observations diagnostic even after a full match. Q09 must reject the substituted trace without publishing evidence.

For [offline trace repeats](docs/decisions/0097-scalar-repeat.md) compile and execute only the reviewed templates in a disposable environment. Keep capture pins and site classifications separate from the files. A digest or site label cannot authenticate a host. Never treat a matched stream as a proof or copy unsanitized capture data into public logs.

### Scalar semantics and resource claims

The [A5 scalar worker](docs/decisions/0020-scalar-signatures.md) uses the existing restricted replay outputs and axiom policy. Review the scalar bounds, signed literal handling, frame construction and signature mapping. Only the reviewed fixture enters the differential Rust harness. Never interpret an extracted signature as proof of safety.

For [A6 guarded returns](docs/decisions/0026-guarded-returns.md), review the source spans, split between guards and fallthrough, expression encoding and earlier callee bindings. The isolated worker checks the exact consumer table under the existing axiom and output restrictions. Only the reviewed A6 fixture enters the Rust harness.

The [A7 loop experiment](docs/decisions/0037-terminating-loops.md) compiles and executes the reviewed Rust harness as the caller. Keep the executable corpus separate from loop proof obligations. Review the initial state predicate and rank independently of test output.

The same worker checks [F3](docs/decisions/0021-scalar-lowering.md) with its original output restrictions. Review the typed operand stack, call linkage, observation relation and canonical image codec. Only the linked typed blocks execute. Keep source and target findings scoped to the same program.

The [measurement checks](docs/decisions/0042-measurement-scope.md) compare local diagnostic fields. Keep the harness trusted and exclude benchmark records from replay inputs. For [H5](docs/decisions/0077-h5-evaluation-records.md), independently freeze the study plan and obtain replay observations from the consumer. Neither matching records nor a held-out label authenticate the experiment or its costs.

The [joint budget](docs/decisions/0061-joint-budget.md) can tolerate a measured overrun only on a complete run. Never count an incomplete replay, timeout or missing measurement as an allowed overrun.

[D1 resource bounds](docs/decisions/0027-f3-resources.md) use the same isolation, output limits and axiom checks. Review the unit charges, behavior on faults and binding of the complete cost table to the source program and F3 image. Keep the candidate calculation and host measurements outside the proof. Never use these abstract counts to relax worker quotas.

For [D2 peak storage](docs/decisions/0033-peak-storage.md), review packed argument transfer, suspended operands and frame lifetimes on success and fault. The consumer fixes the D1 or D2 theorem before reading the table. Preserve separate checker identities and verify the exact linked image even if a substitution has identical resource bounds.

The [D4 arena checker](docs/decisions/0053-slot-arena.md) fixes the layout and budget independently of the submitted table. Check the original D2 peaks, region boundary and exclusive end even when total bytes agree. A model offset is never permission to access memory.

For [D3 guarded returns](docs/decisions/0039-guarded-bounds.md), keep the expected A6 table and F3 image under consumer control. Review the guard order, first faults and the resources retained during calls. Equivalent renderings can hide a source substitution. Identical costs can hide a changed image.

### Historical comparisons and conformance

[I4 comparisons](docs/decisions/0022-checked-comparisons.md) require consumer-selected contract matrices. Review the declared scope, rank conversion, named definitions, goal construction and target bindings. The restricted worker checks implication or its negation independently per direction. Treat matrix metadata and reports as diagnostic. Never use a comparison to authenticate historical definitions or authorize a deployment.

For [I5](docs/decisions/0023-historical-implementations.md) retain both expected matrix digests under independent consumer control. Protect the reviewed definition set and the private object directory from concurrent writes. Treat a matching archive as evidence of byte identity under those pins. Publisher identity, freshness, actual execution and contract conformance require separate checks.

[I6](docs/decisions/0029-implementation-conformance.md) checks normalized conformance only under the supported scalar semantics and explicit finite domain. Protect the current rank translation, entry binding and witness decoder alongside the I5 checker. Treat a missing or unproved entry as unresolved. A successful diagnostic exit may include a checked violation. Historical source stays inert, and the separate Rust differential uses reviewed example literals only.

For [I7](docs/decisions/0051-domain-partitions.md) keep the complete partition list, table, entry, result band and image in one consumer goal. Reject holes, duplicate coverage and changed subjects even if the remaining intervals agree. Check each local witness against its own input band before reporting the full-domain finding.

### Independent reproduction and release evidence

For X6 independent reproduction, the [Q01 comparator](docs/decisions/0043-reproduction.md) cannot authenticate host independence. Review collection logs separately and obtain both pins outside the reports.

For S4.2, keep qualification cases Q01–Q21 distinct from validation gates V1–V7. Each applies within a specific support matrix. For [S4 comparisons](docs/decisions/0028-release-coverage.md) retain the reviewed plan pin outside the submitted evidence and protect the checkout and observation files against concurrent edits. Treat all observations as untrusted data. A submitter can copy expected results without running a test. Keep raw records private, independently verify each result and never authorize a release from coverage.

### Platform and device assumptions

The [G2 byte stencil](docs/decisions/0080-gather-numerics.md) assumes a completed G1 gather. A wrapping result can hide either checked overflow. Keep the fault stage, active slot and launch verdict distinct. The Rust fixture observes CPU arithmetic only. Review [F9 caller selection](docs/decisions/0161-tiled-gather.md), tile rotation and padding independently of scalar arithmetic. Withhold the entire observation if a reached leaf becomes unavailable.

The [G1 workgroup model](docs/decisions/0054-workgroup.md) runs only synthetic launch schedules on the CPU. Keep the memory model, disjoint storage and launch limits explicit. A successful schedule gives no authority to load code, allocate device memory or dispatch a hardware kernel.

The [G1 use guard](docs/decisions/0073-platform-premise-withdrawal.md) assumes consumer-owned observations and time. Only the supplied simulation is modeled. The separate offline worker writes one answer file. Its observations and benchmark results have no release authority.

## Build threat model

The [S0.3 build](docs/engineering.md#offline-build) executes repository code. Its inputs are the reviewed checkout, pinned compilers, host tools and public fixtures. Protect the developer account, CI credentials, source bytes and build results. Run unreviewed changes only on disposable hosts without secrets. Do not pass user-supplied Rust or Lean programs to this build.

| Risk | Current control | Remaining trust |
| --- | --- | --- |
| A changed toolchain or installer | Review changes to release pins and the archive digest together. Bootstrap checks the Lean download and every build verifies the staged bytes before extraction. | Trust rustup, its distribution service, the reviewed Lean digest, the local Rust installation and the host. Version strings cannot authenticate installed files. |
| Dependency or configuration drift | Require a frozen Cargo lockfile, no external crates, no Lake dependencies, temporary build directories and a limited compiler environment. | The native build rejects Cargo overrides at the repository root and above the temporary workspace. The host, system libraries, checked-in source and linker remain trusted. |
| An untrusted PR changes build logic | Hosted CI checks out the specified revision without persisting credentials. After setup, the full check runs in a separate network namespace as an unprivileged user. | Setup has network access. A PR can modify the workflow and tests. Review those changes independently. Network isolation alone cannot contain malicious code. |
| Misleading output or a stale result | Bound captured output as it arrives, enforce command deadlines, compare every byte, fail on nonzero exits and check the working tree. | A shared mistake in the specification or tools can survive the corpus. Worker resource limits do not cover the whole build, the host or unrelated jobs. |

If a pin or compiler is suspect, stop using affected results. Preserve logs, restore tools from independently reviewed sources and repeat the clean build. Follow the [incident procedure](docs/qualification.md#5-incident-and-upgrade-procedure) for any affected claims.
