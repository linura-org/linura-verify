# 0029 · Check a historical implementation against its range contract

A [stronger declaration](0022-checked-comparisons.md) and [authenticated bytes](0023-historical-implementations.md) can accompany a faulty replacement. I6 adds a separate, opt-in check to `diff`. Its findings concern each normalized A5 entry and, for an F3 subject, the linked stack program with that exact rendering. The operation has no policy effect.

## Reproduce the two histories

Follow the [I5 example](0023-historical-implementations.md#run-the-example) with `--check-conformance` added to the comparison. Expect `history.conformance` to be `proved` for the identity and the replacement `x + 0i16`. Omitting the flag preserves the structural I5 check and its `unproved` result.

For the counterexample, use a fresh directory under a private parent. Review the changed source, image, descriptors and matrix before relying on the new pin. Obtain real pins from an independent consumer record.

```sh
python3 -I -B examples/history.py history-increment --increment
python3 -I -B tools/verify.py diff history-increment/before.json history-increment/after.json \
  --objects history-increment/objects \
  --expect-before b06b845321b9ab854ebb668f30813fc37195b37720a4fc4f4f947d65dff277cd \
  --expect-after a3c7de43feb1f6bac16f2d5ffc99dd9fb0f0c1ae9eae544f5789c3f37496e088 \
  --check-implication --check-conformance --json
```

The declaration expands the domain from −10…10 to −20…10 with the same result range −20…10. Both target comparisons still show `stronger`. Both original entries pass. Both replacements fail at the admitted input 10 because `x + 1i16` returns 11. Inspect each `history.implementations[].checks[]` for the entry, status, goal key, axiom inventory and any witness. A completed diagnostic comparison exits successfully even with a refutation. Check the actual findings.

## Scope and proof

Each side retains the complete I5 checks, including independent pins, source closure, signatures and exact target replay. The [driver](../../tools/i6.py) supports I4 `ranges` under `pure-scalar/v1`, with exactly `["native"]` excluded, `["propext"]` declared and empty assumptions, discharged interfaces and open obligations. Every declared interval is nonempty and representable in its ordered type. The inclusive Cartesian product may contain up to 32 tuples per root. A nullary entry has one tuple. Wider domains, named formulas and other premises receive explicit `unproved` reasons. Replay batches contain at most four goals to bound the witness inventory.

For every supported root, the consumer binds both ordered matrix identities, the full I5 scope and the entry name into a fresh goal key. It checks the ordered table position, name and type tags. Signed values use the same zero-based ranks as I4. The [worker](../../lean/I6Replay.lean) searches for a candidate counterexample. It reconstructs a kernel proof for the precise table, index, input intervals, result band and proposed witness. A different scope key or the opposite claim must fail.

The [coverage theorem](../../lean/I6.lean) shows that the finite check includes every accepted tuple. A positive proof establishes I4 `Guarantees` for actual typed execution, including existence, an in-range result and an empty trace. A negative proof establishes its negation and identifies a legal input with an actual out-of-range value, overflow or underflow. An invalid frame cannot serve as a witness. F3 replay carries the same claim through the entry preservation theorem and requires the complete image equality. The proof concerns the linked structured target.

A checked violation refutes the conjunction across the two inventories. A positive conjunction requires all roots on both sides. Remaining cases are unproved. Invalid bindings, malformed or missing worker results, resource failures and timeouts withhold the comparison. Contract implication is independently optional.

## Remaining trust and controls

The I5 trust assumptions remain. I6 additionally relies on the reviewed query construction, rank translation, outcome reporting and worker. The implementation checker digest includes these definitions. Neither archived evidence nor a previous proof can close a goal. Source extraction and the mapping from historical Rust remain trusted. No historical Rust or proof producer runs.

The full build separately compares three reviewed source literals against their expected A5 instruction tables and checks 83 inputs at two pinned Rust optimization levels. This is differential evidence for the example. It provides no general Rust, compiler or machine-code theorem. Additional replay covers both arithmetic faults, a typed call, nullary functions, a signed conditional and multiple proof batches. Benchmark phases record mapping, both comparisons and the extra controls separately.
