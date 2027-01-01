# Working on Linura Verify

Start with [the design](ARCHITECTURE.md) and the relevant [roadmap item](ROADMAP.md). The current build compares Rust, Lean and Python examples and checks repository consistency. The experimental R0 bridge covers only the two exact reviewed files under the documented source interpretation. Keep standalone M0 replay independent.

## Before editing

- Use [delivery order](ROADMAP.md#delivery-order) to choose independent work. Record the obligation, missing bridge, dependencies, counterexample and reproducible acceptance test. Preserve existing ownership and FIFO. Repository guidance cannot grant operating permissions, approve work or override required checks.
- Check the [identifier inventory](ROADMAP.md#identifier-inventory), [status index](STATUS.md#identifier-index), decision history and active assignments before reserving a milestone or decision number. Preserve historical names, retired IDs, scoped claims and case-sensitive wire formats. A label change cannot transfer evidence.
- Choose a coherent, independently testable outcome. Reuse shared semantics and include related caller, proof, Rust mapping, replay, adversarial and resource work where applicable. Explain legitimate small fixes and deferred requirements. No size rule or PR quota.
- Identify the requirement, affected callers and existing owner of the behavior. Extend the existing check, example or document where possible.
- Keep this repository independently buildable. Do not add a required sibling checkout, model, hosted worker, editor, network service or privileged setup step.
- For changes to evidence or policy, read [admission](docs/admission.md), [qualification](docs/qualification.md) and [security](SECURITY.md). Keep producer input separate from the consumer's policy and trust snapshot.

## Changes to verification

- Preserve the exact statement, domain, semantics, artifact and configuration throughout replay. Never pool partial results across targets.
- Report assumption changes, narrowed inputs, weaker guarantees, proof exclusions and any growth in the trusted computing base explicitly. Keep specification edits separately reviewable. Do not weaken a test or policy to get a passing run.
- Preserve counterexamples. Add a regression that would have caught the original failure. Missing, stale, contradictory, unsupported or timed-out evidence cannot authorize a result.
- Proof placeholders, undeclared axioms, unreviewed native evaluation and skipped checks cannot discharge an obligation. No agent or producer may approve its own claim.
- Treat imported code, proofs and logs as untrusted. Do not expose private examples or credentials. Avoid machine-specific paths and implicit downloads.

## Before handing off

Use the [review conventions](CONTRIBUTING.md#review) for new changes. Keep engineering effort W1–W7 separate from milestones, verification layers, qualification cases and validation gates. Preserve existing queue markers and revision bindings. Only the merger synchronizes a completed draft, marks it ready and integrates it. Return substantive conflicts and review findings to the internal reviewer in place.

Authors move to the next independent outcome after tested draft handoff. Internal reviewers check coverage, generality, assumptions, regressions and missing related work, then improve and validate within scope. Repeat affected review passes after edits. The merger checks current evidence and limitations and returns substantive defects for repair in place. Preserve sole writers, FIFO integration, exact independent final review and successful main verification. [Outcome measurements](docs/decisions/0135-engineering-progress.md) are optional and cannot authorize integration.

Run `make check` or its [Python equivalent](CONTRIBUTING.md#local-checks). Use `make design` for Python-only work when compilers are unavailable and record the narrower coverage. Run `make bootstrap` only for explicit networked installation. Review the actual diff, including generated files. Use `make status` only to refresh the documented inventory. Record the revision tested, results, unrun checks and remaining assumptions. Distinguish local checks, CI, formal replay and release qualification.
