# 0010 · Local policy and recovery

S3.3 adds a consumer decision to the [local evidence store](0009-local-evidence.md). A proof can remain valid under yesterday's definitions after a checker has been withdrawn. The consumer therefore keeps its current policy outside the store and checks eligibility again when using the proof.

The only action here is experimental R0 evaluation of both reviewed sources. A successful command cannot deploy code or qualify a release. The existing [offline commands](0008-offline-interface.md) remain useful for examining historical results and testing proof validity without granting policy approval.

## Consumer setup

Use a trusted Linux account and a local filesystem supporting directory locks, atomic replacement and directory synchronization. Keep the checkout, environment, clock, quarantine and policy directory under consumer control. The policy directory and evidence store must be separate, private and free of symlinks. Neither may contain the other. Keep the policy directory out of backup restores of evidence.

Run the following from the repository root after provisioning the pinned tools and running `make proofs`. Inspect the full plan, local checker, assumptions, target and proof provenance before approving an identity.

```sh
python3 -I -B tools/verify.py plan --json > plan.json
python3 -I -B tools/verify.py replay --expect-plan plan.json --store evidence --json > result.json
python3 -I -B tools/verify.py explain result.json
```

The replay prints the stored manifest name on standard error. Use the plan and checker digests from the **consumer's own reviewed run**. Never copy policy choices from a candidate report. The plan digest covers the complete canonical plan envelope, including the Rust configuration, both graphs, contracts, assumptions and checker trust references.

Prepare a canonical `linura-verify.policy/v1` JSON file. Use sorted keys, no spaces between tokens and one final LF. For example, set the shell variables `checker` and `plan` to the two approved digests. This example writes a one-hour policy for the first activation.

```sh
python3 -I -B - "$checker" "$plan" > reviewed-policy.json <<'PY'
import json, sys, time
now = int(time.time())
policy = dict(format="linura-verify.policy/v1", epoch=1, valid_from=now,
              expires=now + 3600, checker=sys.argv[1], plan=sys.argv[2], revoked=[])
print(json.dumps(policy, sort_keys=True, separators=(",", ":")))
PY
python3 -I -B tools/verify.py activate --trust consumer --policy reviewed-policy.json --previous-epoch 0
```

The consumer chooses the validity window. Unix seconds include the start and exclude the expiry. Epochs are positive integers up to 2⁶³ − 1. The snapshot is complete at each epoch. Carry forward all outstanding revocations in `revoked`, a sorted, duplicate-free array of at most 128 lowercase SHA-256 digests of checkers, plans or proof packets. An empty array explicitly declares no revocations. A revocation overrides approval. Policy files are limited to 16 KiB.

## Migration and evaluation

Set `manifest` to the stored filename from replay and `receipt` to the filename printed by migration. Keep the selected identities under consumer control.

```sh
python3 -I -B tools/verify.py migrate --trust consumer --from-store "evidence/$manifest"
python3 -I -B tools/verify.py evaluate --trust consumer --from-store "evidence/$receipt" --action evaluate
```

| Input | Reader and effect |
| --- | --- |
| Local v1 replay | `migrate` verifies the historical links and uses only the original proof bytes for a fresh check against the current approved plan. |
| Receipt v2 from an earlier epoch | `migrate` performs the same fresh check and links the replacement to the previous receipt. |
| Receipt v2 for the current policy | `evaluate` checks the exact action, policy, immediate predecessor, packet, replay and current checkout. It repeats kernel replay and requires agreement with the recorded result. |
| Unknown revision, incomplete link or v1 submitted for evaluation | Refuse. There is no fallback reader. |

Migration preserves the original files. It publishes the canonical replay, a historical policy copy and finally a content-addressed receipt. The v2 receipt links the immediate predecessor, new replay, action, epoch and policy digest. Checking one predecessor bounds the work independently of history length. This link records continuity of proof bytes. It cannot authenticate who wrote an archive or establish earlier approvals. The consumer never installs an archived policy automatically.

The library exposes the same operations through [verification.py](../../tools/verification.py). Require a complete successful `evaluate` report for the intended receipt. A receipt alone carries no authority. Evaluation holds a shared policy lock only while reading and at the final check. It rejects a change during the unlocked proof work, rechecks the checkout, proof, local quarantine and expiry, and returns a point-in-time result. This provides no lease for a later external action.

## Rotation and incidents

1. On a suspected checker fault, stop relying on affected results. Install a new complete policy with a higher epoch and the checker digest in `revoked`. Supply the last installed epoch to `--previous-epoch`. Zero is for commissioning only. Writers use an exclusive lock and compare the prior epoch before replacement.
2. Preserve originals. Restore only the evidence directory. Keep the current policy, revocations and quarantine intact. Missing or expired trust, lock contention and a policy change during replay withhold use with exit 5. Revocation, an obsolete receipt or a wrong plan gives exit 2. See the [exit contract](0008-offline-interface.md).
3. If activation is interrupted, inspect the protected `current.json` before retrying. A failed synchronization can leave the new name visible. Recover a lost trust directory from an independently established current policy and epoch. The local mechanism cannot detect rollback of the protected directory or clock itself.
4. Review the repaired checker, regenerate the plan and install a new epoch. Migrate the old receipt, then evaluate the new one. Repeat after interruption. Orphan proof, replay or policy objects grant no approval.

[Policy tests](../../tests/test_trust.py) cover boundary times, stale epochs, checker rollback, interrupted writes and changes during replay. The [native exercise](../../tools/trust_checks.py) runs in `make check` with the producer and original packet removed. It logs one elapsed-time sample for stored replay and evaluation outside the decision. These samples do not establish performance budgets.
