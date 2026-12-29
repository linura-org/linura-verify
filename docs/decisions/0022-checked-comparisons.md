# 0022 · Compare contracts across revisions

I4 adds multi-target contract matrices to the [offline interface](0008-offline-interface.md). Use it during requirement review to ask whether the replacement contract protects every original call. The check concerns the declared formulas. To rely on an implementation, separately establish that it meets its contract on the specified target.

## Try the example

```sh
python3 -I -B tools/verify.py explain profiles/i4/before.json
python3 -I -B tools/verify.py diff profiles/i4/before.json profiles/i4/after.json
python3 -I -B tools/verify.py diff profiles/i4/before.json profiles/i4/after.json --check-implication --json
```

The first two commands only inspect data. The last command requires the [pinned offline tools](../../CONTRIBUTING.md#local-checks) on the supported Linux host. The equivalent library operation is `verification.diff(before, after, check_implication=True)`. Exit zero means the diagnostic report was produced. Read the findings even on success. No comparison can authorize admission, policy changes or a release.

The [original](../../profiles/i4/before.json) and [replacement](../../profiles/i4/after.json) declare five example configurations on two logical targets. They deliberately include incompatible requirements. They make no assertions about deployed platforms.

| Configuration | New contract relative to old | Reason |
| --- | --- | --- |
| Source A2 and stack F2 | Equivalent | Both forms of subtraction return the same result on every byte pair. Each target gets its own check. |
| Source A3 | Stronger | Saturation preserves exact addition wherever the sum fits and also accepts larger sums. The converse fails at `(254, 2)`. |
| Stack F1 | Incomparable | At `(254, 2)` wrapping returns 0 and saturation returns 255. Neither implies the other. |
| Stack F3 | Weaker | The lower input bound moved from −10 to −5. The original call `(-10, false)` lost its guarantee. |

## Construct a matrix

Use [canonical JSON](../../tools/evidence.py) with one trailing newline, at most 1 MiB. The top-level fields are `format` set to `linura-verify.guarantees/v1`, a `revision` identifier and `entries` with one to 32 records. Each record requires all fields shown in the example.

- The exact triple `target`, `configuration`, `entry` identifies a row. Keep distinct build configurations separate. Changing a key produces a removal and an addition. Duplicate keys fail.
- `requirement` identifies the original obligation. `root` names the theorem. `subject` identifies the revision's implementation or model. `semantics` pins the interpretation shared by the two rows. Use immutable identifiers and keep the original matrix under consumer control.
- `assumptions` maps premise identifiers to descriptions. `axioms`, `exclusions`, `open` and `discharged` are sorted lists of distinct identifiers. List each interface under at most one of open and discharged. Both matrices must declare their inventories. An empty inventory explicitly declares none.
- `evidence` is a lowercase SHA-256 digest or `null`. A change confined to available evidence digests is recorded as `evidence_only`. A digest cannot prove a formula.
- `contract` supplies a registered formula or closed scalar intervals. A contract requires progress, success and an empty event trace. Arbitrary Lean input and custom predicates are excluded.

Identifiers contain 1–128 ASCII characters, begin with a letter or digit and may also use `_./:+-`. A premise description is at most 256 printable ASCII characters. A row may contain up to 32 premises and 32 identifiers in each list. The output must fit the same record limit.

### Formula semantics

Named formulas take two bytes and return a byte. The worker resolves them against local definitions. `remaining.v1` and `remaining.v2` use [A2](../../lean/A2Contracts.lean). `credit` is saturating addition. `exactSum` requires a sum at most 255. `wrap` returns the sum modulo 256. `distance` is absolute difference. `threshold` returns the first byte when it exceeds the second and zero otherwise. The registered rules cover identity, both A2 revisions, saturation versus exact addition and saturation versus wrapping. Other pairs remain open.

For `formula` set to `ranges`, supply `inputs` as an ordered list of zero to 32 intervals and `result` as one interval. Each interval is a triple of [A5 type](0020-scalar-signatures.md), inclusive minimum and inclusive maximum. Encode the bounds as canonical decimal strings, including for 128-bit values. Use 0 for unit and 0 or 1 for booleans. Empty, out-of-range and ill-typed intervals fail. The accepted inputs form the Cartesian product. The result interval is independent of the input.

## Checking a comparison

Compare new to old on the entire original domain. Every original input must remain legal and every result the replacement permits must satisfy the old guarantee. The reverse direction has its own goal. The [driver](../../tools/i4.py) validates the ordered types, converts endpoints to ranks relative to the type minimum and proposes an inclusion proof or a concrete counterexample. [Lean](../../lean/I4.lean) proves the interval rule for arbitrary argument lists. For byte contracts it uses [A3 refinement](../../lean/A3Composition.lean).

The [restricted worker](../../lean/I4Replay.lean) reconstructs both propositions from data. Each goal binds the two canonical matrix digests, target, configuration, entry and direction. The kernel checks the proof or negation under the existing axiom policy. A negative result requires a proved negation. Failed replay, an invalid witness, a stale or partial inventory and resource exhaustion produce no checked report.

The report displays changed scope and evidence separately from implication. A missing target, open edge, unsupported comparison or change to the requirement, semantics, ordered types, assumptions, axioms or exclusions leaves an open comparison. Only two positive proofs establish equivalence. A strict improvement requires a forward proof and a refutation in reverse. The combined implication is refuted if any required implication is refuted, proved only if every row matches and proves it, and otherwise unproved.

The consumer trusts the matrix selection, type and rank translation, goal reconstruction, local definitions, kernel, worker and host. The report records the checker identity. Metadata about roots, discharged dependencies and evidence is declarative. A saved report cannot authenticate those records. [I5](0023-historical-implementations.md) can independently authenticate the source and image bytes against consumer pins. Historical R0 snapshots retain the [I3 behavior](0008-offline-interface.md#reviewing-a-guarantee) and cannot serve as I4 proof inputs.
