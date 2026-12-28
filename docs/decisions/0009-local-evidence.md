# 0009 · Keep proofs for fresh offline replay

[S3.2](../../ROADMAP.md#first-release) extends the [offline interface](0008-offline-interface.md). A local store keeps the proof bytes and the exact experiment that checked them. A reader can repeat the experiment with the producer and original packet removed. Every use goes through the existing consumer.

## Save and repeat a check

Start from a [prepared checkout](../../CONTRIBUTING.md#local-checks) on Linux x86-64. Keep the evidence directory under your own control, separate from build outputs. Choose a private path on a local filesystem that supports hard links and directory synchronization. Its parent must exist. The example creates a new directory under your home directory.

```sh
store=$(mktemp -d "$HOME/linura-evidence.XXXXXXXX")
make proofs
python3 -I -B tools/verify.py replay --store "$store" --json > target/run.json
```

Check for exit 0. Standard error gives the filename `replay-<digest>.json`. The digest covers the exact JSON output including its final newline. Use the reported name or derive it from that run with the following commands.

```sh
digest=$(sha256sum target/run.json | cut -d ' ' -f 1)
record="$store/replay-$digest.json"
python3 -I -B tools/verify.py replay --from-store "$record" --json > target/repeat.json &&
    cmp target/run.json target/repeat.json
python3 -I -B tools/verify.py qualify --from-store "$record"
```

The first command requires a successful fresh replay. Compare the two complete outputs only after that command succeeds. The last command still returns exit 5 because release qualification remains open. Use `--expect-plan` to impose a separate consumer plan on either operation. Select one packet source per invocation. An explicit packet and a stored replay cannot be combined. A missing object stops the command.

From Python, call `verification.replay(packet, store=directory)` or `verification.replay(from_store=manifest)`. The [library](../../tools/verification.py) returns the same result as direct replay. The saved manifest is also a normal diagnostic input for `explain` and `diff`.

## Commit and recovery

- The [writer](../../tools/storage.py) hashes the original bytes of each proof and the canonical bytes of each replay report separately with SHA-256. The report already binds the packet, both requests, graphs, statements, assumptions, checker, target and decisions. The existing [typed proof reference](../evidence-format.md) must also match the packet.
- Each file is staged privately in the destination directory, flushed and synchronized. Linking it to the content address publishes complete bytes without replacing another writer's file. An existing address must contain identical bytes. The writer synchronizes the directory after each publication, with the proof first and the manifest last.
- Readers open one named manifest and its referenced proof. They ignore staging names and unreferenced proofs. A crash can leave either behind. A failure after publication can leave a complete record even if the caller received no success. Repeat the check. Never infer success from file existence.
- Preserve the store while readers and writers are active. There is no automatic deletion, repair, quota manager or garbage collector. After stopping all users, remove abandoned staging files and retain every proof referenced by a retained manifest. Preserve [quarantine](0005-model-replay.md#isolation-and-disagreements) separately.

The store directory must be owned by the caller and inaccessible to group and other users. Keep the directory and its ancestors stable and free of symlinks. The host, account, filesystem, consumer checkout, local policy and toolchain remain trusted. The storage module joins the driver inventory. A digest identifies bytes and gives no guarantee about who wrote them.

## Invalidation

The two current source units share one subject and one packet. The consumer compares the stored plan to the reconstructed plan before entering proof replay. It verifies the complete result against the stored one after replay. A changed premise invalidates every statement bound to that subject. A different result cannot replace a historical record.

To check a revised subject, derive and review a new plan, then submit the proof bytes directly with `--packet` and the new `--expect-plan`. Store the new result alongside the old one. Identical proof bytes occupy one object. This profile rechecks the complete graph on every run. No cached verdict, intermediate theorem or producer output skips a kernel check.

### Q14 comparison

Only the [Q14 experiment](../../ROADMAP.md#selective-replay) selects a subset of the Lean source roots. The driver writes the requested names in the private worker directory. The public driver requests and validates both entries. A partial inventory cannot satisfy a public request.

Within a trial, the consumer derives the dependency graph anew. It splits the revision 1 case file into ordered references to byte pairs and results. All other source inputs, including the alternate model used by the negative controls, remain in the shared context. Reuse requires the same packet, context, entry and transitive premises. The consumer checks the complete ordered inventory against the revised clauses and derives fresh request-bound statements for all twelve obligations. Only the comparison trace leaves the trial. No experimental index or result enters the store.

## Producer isolation and attempts

The [restricted worker](../../tools/isolate.py) runs proof construction, its dependent tests and export separately under the [same resource limits](0005-model-replay.md#isolation-and-disagreements) as the checker. The compiler writes a single precreated temporary file and renames it in a private directory. The parent checks that directory for exactly one regular, bounded module before making it available to the other producer steps. The test has no writable file and export can write only its precreated packet. The consumer starts in a separate empty workspace after the producer workspace is gone. Only the packet crosses that boundary.

The local deterministic producer gets one attempt. An ordinary `make proofs` starts a new job. To share one attempt across concurrent launchers or restarts, give the same consumer-selected name to every launch, for example `LINURA_VERIFY_JOB=build-42 make proofs`. A name starts with an ASCII letter or digit and may contain letters, digits, dots, underscores or hyphens, up to 64 characters. The parent exclusively reserves and synchronizes `target/proof-jobs/<name>` before launching the producer. Cancellation and failure still spend the attempt. The worker cannot change the marker. Protect that directory across restarts. A new checkout, deletion of the marker or a new name starts a separate budget. Replay of complete evidence is independent of this budget.

## Qualification scope

The [fault tests](../../tests/test_storage.py) cover interrupted and concurrent publication, worker failure, changed objects, conflicts and exhausted jobs. The [native check](../../tools/native.py) compares direct and stored replay after removing the original packet, changes a shared input and checks a false required result separately. These are local regressions for Q07, Q08, Q13, Q14, Q18 and Q19. The [policy guide](0010-local-trust.md) covers revocation and migration for experimental use. Power-loss testing, hostile multi-user storage, distributed retry accounting and release qualification remain open.
