## Change

Explain the problem and link the affected requirement or [roadmap item](https://github.com/linura-org/linura-verify/blob/main/ROADMAP.md#identifier-inventory). Prefer one primary milestone in a new title. Include related milestones only when they share the obligation.

State the engineering outcome, its prerequisites, affected callers and reproducible completion criterion. Explain any scope boundary or remaining related work. Reuse the same outcome identity for related contributions when [reporting progress](https://github.com/linura-org/linura-verify/blob/main/docs/decisions/0135-engineering-progress.md).

Record one primary [work allocation category](https://github.com/linura-org/linura-verify/blob/main/ROADMAP.md#delivery-order) W1–W7 and any secondary contributions separately. Count measured active engineering time once, or report it as unknown.

## Verification impact

Identify applicable verification layers, qualification cases and validation gates separately. Which claims, assumptions, dependencies, target configurations or trust boundaries change? Explain any new exclusions or weaker guarantees. For a fix, describe the failing case.

## Evidence

- Exact revision, profile, configuration and reproducible commands
- Results, including negative cases, replay and resource observations
- Separate model proofs, Rust correspondence, native and physical evidence, independent reproduction and qualification
- Checks left open and why

If the patch changes a specification and its implementation, identify the contract change separately for review. Remove sections that do not apply.
