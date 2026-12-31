# 0008 · Use one evaluator for the offline interface

[S3.1](../../ROADMAP.md#first-release) exposes the existing [source consumer](0007-source-decisions.md) through a [Python library](../../tools/verification.py) and a [command line](../../tools/verify.py). Both use the same fresh replay, statement projections and [decision rules](../admission.md). A second evaluator in a new language would require another implementation of each rule. A packaged Rust interface remains future work.

## Run an experiment

Start from a [prepared checkout](../../CONTRIBUTING.md#local-checks) on Linux x86-64. In a fresh directory for reports, keep each output separate and check the exit status before reading it. These commands run from the repository root.

```sh
mkdir -p target
python3 -I -B tools/verify.py plan --json > target/plan.json
make proofs
python3 -I -B tools/verify.py replay --expect-plan target/plan.json --packet target/m0-proof-terms.json --json > target/replay.json
python3 -I -B tools/verify.py explain target/replay.json
python3 -I -B tools/verify.py diff target/plan.json target/replay.json
python3 -I -B tools/verify.py qualify --expect-plan target/plan.json
```

`plan` uses the pinned Rust front end without loading a proof. `make proofs` is the separate producer step. Skip it if you already have a packet from the same reviewed definitions. Supply the packet's regular file path directly to `replay`. The consumer reads the bytes for this run only, checks both functions and fails if the packet changes. An explicit path never falls back to the default `target/m0-proof-terms.json`. Keep the file and its parent directories free of symlinks.

Use `--expect-plan` when review and replay happen at different times. Keep the reviewed `plan --json` file under consumer control. The checker reads it once, reconstructs both plans from the checkout and compares every request, graph and statement before proof replay and again on return. A difference produces `PLAN_MISMATCH` and exit 2. Inspect the changes with `diff` before reviewing a replacement. Without this option, replay checks the current checkout. Each path option may appear only once.

`explain` shows the obligation, projection, direct prerequisites, assumptions and recorded reasons. A replay snapshot also supplies the proof roots, packet digest and axiom inventory. `diff` lists changed request fields, affected statements, changes to required cases and differences in the recorded evidence. A plan and its matching replay have the same statements. Try the [contract change](0007-source-decisions.md#try-a-contract-change) and compare the new plan with the old one. Both functions share a subject, so a changed contract can invalidate all twelve statements.

`qualify` performs fresh replay, then reports the open [release gates and case assignments](../qualification.md). A successful experiment still returns exit 5 for this command. The report lists pending release evidence. It does not run the entire qualification matrix or authorize a release.

## Reviewing a guarantee

I3 extends the diagnostic output of `explain` and `diff`. For I3, both commands accept internally consistent R0 plan or replay snapshots for the two supported entries on the pinned target. They read each input once. Neither runs the checker. The JSON field `diagnostic_only` is always true.

For each entry, `explain` connects the [requested guarantee](../../ARCHITECTURE.md#reviewing-the-top-level-theorem) to the root, specification, source-to-model direction, target configuration and exact input references. Each claim names its statement reference, theorem field, prerequisites, assumptions and recorded reasons. The local readings of [the two formulas](../../lean/Arithmetic.lean) describe the intended requirements. They cannot authenticate a historical definition with the same name.

The domain is the full byte square. Cases and branch witnesses supplement the universal requirement. Changing a witness changes both the contract and model references. Unsupported domains, targets and unknown fields fail inspection. Layer codes follow the [profile](../first-profile.md). A plan has no recorded proof or axiom inventory.

`diff` compares the whole validated plan for each entry. Read `scope_changes` before comparing evidence. It gives the old and new values for changed request fields and coverage. A changed semantics reference identifies a different subject even if the printed theorem name survives. The report also shows changed witnesses and added or removed case triples.

| `change_kind` | Meaning |
| --- | --- |
| `review_required` | A plan, assumption description, recorded root axiom set, supplied policy or applicable revocation changed. |
| `recording` | The same plan appears once alone and once with replay evidence. |
| `evidence_only` | The two replays differ in recorded evidence with identical plans, assumption descriptions and root axioms. |
| `unchanged` | The entry has identical plan and result data and any supplied policies agree. |

For two replays, `assumption_changes` pairs the recorded descriptions with the claims that use each premise. `axiom_changes` lists additions and removals for that root. Both are `null` when either inventory is unavailable. An empty object means both inventories were present and agreed. A changed policy reference still requires review even when the descriptions are unavailable. The existing `invalidated` list reports statement identity changes, which can be broader than the claims using a changed premise.

[Trust paths](0068-trust-paths.md) show each use through both graphs. R0 `explain` accepts an optional `--policy` file. For `diff`, pass `--before-policy` and `--after-policy` together. The library keywords are `policy`, `before_policy` and `after_policy`. A changed snapshot sets `policy_changed` and takes precedence over `unchanged`, `recording` or `evidence_only`. An unchanged snapshot can revoke a different packet. No inspection consults current time or changes a recorded disposition.

For R0 snapshots, implication remains `unproved`. Use [I4](0022-checked-comparisons.md) to compare explicit multi-target contracts with fresh kernel checks. A different proof packet, fewer axioms or a smaller set of required examples cannot establish that a replacement preserves or strengthens the guarantee. Review the actual definitions and replay under the intended policy. The CLI and library belong to the [checker inventory](../../tools/native.py), so upgrading them changes checker and subject identities. Review the new plan before [policy migration](0010-local-trust.md#migration-and-evaluation).

## Call the library

From Python in the repository root, use the same operations without reading progress logs.

```python
from tools import verification

result = verification.replay(
    "target/m0-proof-terms.json", expected_plan="target/plan.json"
)
for name, row in result["evaluations"].items():
    print(name, row["decision"]["disposition"])
```

The library returns the same objects emitted by `--json`. It raises on unsuccessful intake or replay. `verification.explain(path)` and `verification.diff(before, after)` inspect files without running the checker. `verification.qualify(packet, expected_plan=path)` returns a report with a separate qualification disposition. Never reuse a previous return value after an exception.

## Process and data boundaries

The CLI writes one report to standard output. Use `--json` after the command name for compact, sorted JSON terminated by LF. Tool traces go to standard error. Never combine the streams for machine input. R0 command reports use the local envelope with format `linura-verify.local/v1` and an explicit operation. Plan and replay reports contain the existing [metadata records](../evidence-format.md) for both entries. Policy and receipt files have [separate format identifiers](0010-local-trust.md). Files larger than 1 MiB, duplicate fields, unknown revisions, truncated records and inconsistent links fail inspection.

| Exit | Meaning |
| --- | --- |
| 0 | The selected operation completed. A complete `replay` establishes an experimental proof result. Only `evaluate` also checks current local policy at use. |
| 1 | Interruption, worker failure, failed output or internal error. |
| 2 | Invalid input, unsupported record revision, malformed evidence or argument error. |
| 3 | Reserved for a checked refutation. The two supported source claims currently have positive proofs only. |
| 4 | Unsupported execution platform or source feature. |
| 5 | Missing prerequisite, timeout, unresolved check or pending release qualification. |

After argument parsing, failures can produce a report with operation `error` and no decision. A killed process, failed pipe or failed startup can leave partial or missing output. Require a successful process, a complete report, a matching request and current trust before relying on any result. Source errors identify the reviewed entry, the failed rule and a zero-based byte offset. An unknown source error category is an internal failure.

## Trust and limits

The CLI and library join the source checker inventory. The driver checks a bounded local packet and invokes the existing restricted kernel worker. Keep the [checkout and toolchain](../../SECURITY.md#experimental-proof-packets) under consumer control. Only the two reviewed R0 examples, pinned configuration and local development packet format are supported. There is no network fetch, producer fallback, packet installation or deployment action.

Saved reports are diagnostic. A report can be internally consistent and still be fabricated. Inspection checks the declared relationships and cannot establish authenticity, freshness or proof validity. A saved plan can only constrain a fresh check. Neither a plan nor a saved decision can supply proof, policy or trust. [Local evidence storage](0009-local-evidence.md) supports fresh replay. See [local policy and recovery](0010-local-trust.md) for the separate policy-bound evaluation commands. Portable bundle import remains open.
