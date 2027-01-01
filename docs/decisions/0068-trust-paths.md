# 0068 · Report trust at each use

> **Current cross-reference.** J17 tracks the reach of a changed assumption. [J18](0108-selective-impact-proof.md) checks which replay roots a change should invalidate.

## Decision

An assumption can support several claims and reach one claim by more than one route. Replacing a single use with a proof leaves all the other uses in place. Keep the roles along every path and include any premises of the replacement. Compare the meaning, state and ordered edges of each fact even when its name survives.

### Inspect a recorded R0 decision

Use the [offline interface](0008-offline-interface.md) with a saved plan or replay. To isolate a policy change, hold the replay fixed and supply two canonical [v1 policies](0010-local-trust.md).

```sh
python3 -I -B tools/verify.py explain replay.json --policy earlier.json --json
python3 -I -B tools/verify.py diff replay.json replay.json --before-policy earlier.json --after-policy later.json --json
```

The [diagnostic traversal](../../tools/trust_paths.py) takes the validated request, projection graph and available audit for each entry. In `trust_paths.facts`, each ordered edge pairs a role with the fact it uses. In `trust_paths.uses`, start at the entry and follow the roles in `path` to `fact`. For example, both `F → S → D → host` and `F → T → D → host` depend on the same host. An entry also uses the exact input and scope references, plan, policy, checker, packet and root axiom inventory. The joint proof supplies a transitive axiom inventory for the root. It cannot establish the minimal set needed for a particular projection.

| State | Interpretation for inspection |
| --- | --- |
| `discharged` | The replay records an accepted root or projection under its stated premises. |
| `assumed` | A checker, axiom or named assumption remains trusted by that replay. |
| `recorded` | A recorded input or inventory is available. An empty axiom inventory is explicit. |
| `open` | The plan lacks a proof or the inspection lacks an inventory or policy. |
| `supplied` | The operator supplied a policy snapshot or its checker identity. |
| `revoked` | That snapshot lists the plan, checker or packet digest as revoked. |

For a comparison, read `changes` alongside `before` and `after`. These retain the paths to changed facts on each side, including earlier uses that disappeared and new paths to replacements. A change to a supplied policy, including its epoch or window, requires review even for identical evidence. A different packet can also trigger a revocation under one unchanged policy. The original decision and statement identities remain intact.

Supplying snapshots is optional. A comparison requires both or neither. Each supplied file must match its side's plan and checker. The output shows the validity interval and revocations without consulting a clock, opening the active policy directory, authenticating history or running a checker. Files may be fabricated. Only a fresh `evaluate` checks current policy at use. The CLI and traversal join the source checker inventory, so review the new identities before migration.

### Exercise a replacement

In `make check`, [Q12 recovery](../../tools/trust_checks.py) first verifies that revoking the checker blocks actual evaluation after restoring the old store. It compares the archived and replacement policies against the unchanged report. [Q14](../../tools/trust_path_checks.py) separately uses two disposable clients of the real M0 packet. Both initially rely on the same assumption that each arithmetic specification produces a result below 256 on byte inputs.

1. Replace the `credit` use with [a checked derivation](../../lean/TrustRangeReplay.lean) from the exact functional proof. The worker also requires the kernel to reject that term against the other entry's specification.
2. Weaken the bound to 257 under the same name. Only `remaining` has an open requirement. Restore 256 and recover the same observation.
3. Revoke the assumption separately. Only `remaining` depends on it. No worker runs during denial. Recover with a cold index, then withdraw the kernel shared by both clients. Both depend on it, including through the replacement proof.

The selector compares each retained observation with clean replay, including the proof inventory, reasons and paths for each root. On refusal a forward traversal checks the denied roots independently of the reverse index. The `q14.trust_paths` measurement binds the M0 packet, test code and checker identity to all seven steps. Inspect the `Q14 trust paths` line and [regressions](../../tests/test_trust_paths.py). The time covers the paired experiment including controls.

These clients demonstrate a replacement inside the experiment. No approved R0 assumption changes, no selective result persists and public replay still checks both entries. External premises beyond the recorded registry and root audit require separate review.
