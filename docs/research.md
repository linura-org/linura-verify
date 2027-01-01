# Research and tool choices

The [M0 experiment](first-profile.md#lean-model-proofs) checks two arithmetic proofs in Lean 4. The [R0 correspondence check](decisions/0006-source-correspondence.md) applies to two exact Rust files. The tools in the comparison table are candidates for further experiments. Each integration must meet the same [architecture](../ARCHITECTURE.md) and [replay requirements](admission.md).

[Track X](../ROADMAP.md#identifier-inventory) owns the study design. Start with a reproducible question (X1). For a real Rust workload (X2) or a pinned third-party crate (X3), record the exact revision and count unsupported features. Compare tools on matching claims (X4), test specification adequacy with [counterexamples](decisions/0065-specification-mutations.md) (X5) and request independent reproduction (X6). Use the existing [I1 records](real-workload-records.md) to study scaling and effectiveness (X7).

Label each result proposed, implemented, measured, independently reproduced or published according to the available evidence. A second run on the same host remains a measurement. For X8, retain the input manifest, commands, results and limitations together. Cite a publication only when the corresponding artifact is available. The [release review](qualification.md#1-maturity-and-release-evidence) separately evaluates Q01–Q21 and V1–V7 for the exact support matrix.

## Proof checking and extraction

Before adding another backend, establish clean replay in Lean, confirm that the checker sees the expected statement and audit the assumptions. Compare the [Lean external kernel interfaces](https://lean-lang.org/doc/reference/latest/External-Kernels/) and [lean4checker](https://reservoir.lean-lang.org/%40leanprover/lean4checker). Rechecking declarations in the same kernel and using an independent kernel provide different degrees of independence. Neither checks whether a Rust translation was faithful.

**Keep extraction separate from proof.** A compact mapping for a restricted grammar lets us specify the correspondence obligation precisely. Compare an existing MIR-based path as the supported language grows. Include [Rust's undefined behavior rules](https://doc.rust-lang.org/reference/behavior-considered-undefined.html) and the behavior of [Cargo build scripts](https://doc.rust-lang.org/cargo/reference/build-scripts.html) when defining the target and trust assumptions.

**Choose methods by the claim.** An efficient tool is valuable even when its result is only diagnostic. Preserve that evidence and its precise limits. Do not silently promote it when importing it into a proof assistant.

## Candidate tools and experiments

| Work | Technique to evaluate | Integration experiment and boundary |
| --- | --- | --- |
| [NVIDIA cuda-oxide](https://nvidia.github.io/cuda-rust/cuda-oxide/) | Generate selected safety obligations from kernel intermediate code and check them in Lean. | Reproduce an indexed write with launch constraints. Track the exporter, later lowering and host assumptions. Verify the value computed separately from bounds and race freedom. |
| [Jamner, Askerbekov and Chlipala · Verified E-Graphs](https://adam.chlipala.net/papers/EgraphsPOPL27/) | Use a verified equality-saturation procedure in Rocq to automate compiler reasoning. | Prove a small expression rewrite subject to overflow conditions. Require checked correspondence to the actual compiler transformation. The work does not verify rustc. |
| [Erbsen et al. · Integration Verification Across Software and Hardware](https://adam.chlipala.net/papers/LightbulbPLDI21/) | Connect components across layers through a shared theorem about observable I/O. | Design the embedded case study around allowed traces. Identify which hardware-model assumptions require independent validation. |
| [Aeneas](https://github.com/AeneasVerif/aeneas) | Translate supported Rust MIR into a functional representation with a Lean backend. | Compare accepted source features and results against the small reference semantics. Identify the trusted extraction path and unsupported borrow patterns. |
| [Verus](https://verus-lang.github.io/verus/guide/verus-guarantees.html) | Check Rust contracts, invariants and functional properties with automated reasoning. | Verify the same fixture and audit opt-in coverage, trusted library specifications and solver assumptions. Handle termination and resource guarantees separately. |
| [RefinedRust](https://plv.mpi-sws.org/refinedrust/) | Use separation logic and foundational proofs for safe and unsafe code. | Examine the ownership obligations for a small buffer and the trust required in Rust translation. A checked Rocq proof requires a stated cross-system trust policy. |
| [Kani](https://model-checking.github.io/kani/) | Explore bounded execution and obtain witnesses. | Compare arithmetic and small memory cases. Record unwinding and harness assumptions. Reproduce any counterexample against the requested semantics. |
| [RustCompCert](https://arxiv.org/abs/2602.07455) | Study verified compilation for a sequential Rust subset. | Compare the source fragment, memory model and assembly target before planning reuse. A source proof and compiler proof need a common semantics or a checked bridge. |
| [Microsoft verified storage](https://github.com/microsoft/verified-storage) | Specify crash consistency and recovery for persistent storage with Verus. | Design a standalone log with its own storage contract. Vary durable-write and corruption assumptions to see which conclusions survive. |

## Experiment record

For each candidate record the pinned revision, license and deployment constraints, supported features, exclusions, formal statement, translation steps, trusted dependencies, replay method, failure cases, hardware envelope and measured costs. Use the same eligible corpus and resource budget for comparative claims. Record unsupported cases in the denominator.

The [G3 scalar repeat procedure](decisions/0097-scalar-repeat.md) preserves raw Rust calls, executable identities and minimized controls for a second observer. Report missing hardware and unverified collection sites alongside disagreements. The [X5 fixed-buffer study](decisions/0123-buffer-adequacy.md) compares four Rust implementations on the same rejection attempts. Its observations concern the reviewed corpus. Independent reproduction remains open.

Keep an adapter experimental until it passes both its own conformance cases and the common [qualification matrix](qualification.md). If the integration needs an unapproved assumption, retain the result as a diagnostic or propose a separately reviewed profile. A new tool should remove a demonstrated limitation or reduce measured cost without weakening the requested claim.

### Reproduce a progress observation

Pin a clean checkout, toolchains and held-out workload revisions. Run
`make check`, then `make benchmark` using the [repetition protocol](decisions/0013-replay-measurements.md).
Retain the [per-scope counts](decisions/0109-obligation-priorities.md#read-the-evidence),
all raw I1 samples, accepted and rejected implementations, timeouts,
unsupported paths, false admissions, disagreements and minimized
counterexamples. Include machine, CPU, peak memory, proof and evidence
sizes, premise and checker inventories, measured authoring time when
available, incremental invalidation and repair costs. Use `make proofs`
followed by `make verify` and `make verify-source` on a separate clean
consumer with the pinned inputs and original packet to check offline
replay without a producer.

For independent reproduction repeat the full study and regenerate the
tables from raw data. Include a separately selected third-party workload,
its license, upstream revision and changed version. For at least two
applicable alternatives record exact commands, tools, claims, resource
ceilings, bounds, exclusions and assumptions. Keep unmatched semantics
outside comparisons and unsupported cases in the denominator. Preserve
failures alongside successes. Keep packages private until separately
authorized for release. No external tool is a required build dependency.
