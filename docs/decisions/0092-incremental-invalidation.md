# 0092 · Compare selective Python compilation with fresh execution

> **Current cross-reference.** I13 compares selective compilation with clean execution. [ADR 0107](0107-bounded-import-components.md) separates the file inventory limit from the Q14 fact limit.

Extend [Q14](../../ROADMAP.md#selective-replay) to a repository inventory whose set of roots can change. This experiment checks one CI artifact class, CPython compilation of tracked Python source plus its declared local import closure. It executes no candidate modules, tests or proofs. Every revision still needs full CI, cold replay and independent review. This tool cannot qualify a compiler, infer runtime imports or establish that a test or proof can be skipped.

## Run locally

Use a trusted Linux checkout with both commit objects available and an isolated, private state directory outside the repository. Supply full lowercase Git commit IDs. The [driver](../../tools/invalidation.py) ignores the index and worktree for the two input trees. The driver, its Python and its dependencies come from the trusted installation. Never run the driver from an unreviewed tree.

```sh
state=$(mktemp -d) || exit 1
base=$(git rev-parse HEAD^) || exit 1
target=$(git rev-parse HEAD) || exit 1
python3 -I -B tools/invalidation.py "$base" "$target" "$state"
```

Keep using the same state directory for the experiment. No compilation output or prior result is loaded from it. Its lock prevents simultaneous observations and its quarantine marker survives process exit. Do not select another directory to evade a quarantine.

The one-line report identifies both revisions, both inventories, the runtime and target context. It records file changes, ordered direct imports, exact selected, reused and clean module lists, callback nanoseconds and an observation digest. A rename is a deletion and an addition. Time measurements include fresh worker startup, import scanning and serialization. They exclude Git reads, initial graph construction, the comparison itself and unrelated CI work. Both callbacks run on every comparison. A lower selective time alone cannot establish end-to-end acceleration.

## Inputs and invalidation

1. Read complete regular Git blobs by object ID with replacement objects and lazy fetching disabled. Bind path, mode and exact bytes. Treat all non-Python inputs as shared. Changes to toolchain pins, native code, generated tracked inputs, build flags, assumptions, contracts, workflows and policies therefore invalidate **every** Python row. Also bind the trusted replay input inventory, selector and driver globally. Untracked inputs and external tools are outside this compilation profile.
2. The [worker](../../tools/compile_inventory.py) parses UTF-8 data with the standard library. It lists direct static imports, including conditional and function-local imports. Map repository-qualified names and unambiguous bare names in `tools`, `tests` and `examples`. Standard library imports belong to the trusted runtime. The graph describes declarations only. Reflection, alias-based loading, external files opened at runtime and execution effects require separate analysis.
3. The [import scanner](../../tools/import_components.py) groups mutually importing files into indivisible components. Preserve the individual inputs and edges inside each component. The component graph must pass the existing acyclic dependency checks. Proof cycles remain invalid. Changes propagate over both old and new reverse edges. Permit root changes only for complete inventories where every node was and remains a requested root. Existing proof callers keep the fixed-root rule.
4. Bind the CPython executable and detected build library, version, target, flags and trusted driver files. Check the runtime binding again before reporting. Keep the installation and object store stable. The OS, Git, standard library, loader and compiler are trusted for the diagnostic. This is a local comparison, with no cross-host or durable artifact reuse.
5. A fresh interpreter compiles selected sources with fixed flags and logical filenames. A separate interpreter compiles every source with no old artifacts or reverse index. Each derives the transitive read set by a forward walk. Compare exact serialized code bytes and the input bindings for every file, including the files reused from the prior generation. Both workers share the parser and compiler, so a common defect can escape this comparison.

## Failure and recovery

Unresolved, ambiguous or relative imports, wildcard imports, recognized dynamic loading, unexpected module layouts and graph limits force a full compilation and prevent carrying the index forward. A lost or corrupted reverse index also triggers a full comparison. Bound Git trees to 2,048 files, 1 MiB per blob and 16 MiB total. After [ADR 0107](0107-bounded-import-components.md), bound the scanner to 1,024 sources with 64 direct imports each. Keep the [selector](../../tools/incremental.py) at 256 facts and 64 premises per fact. Worker CPU time is limited to 15 seconds, address space to 512 MiB and output to 32 MiB. A malformed tree, invalid source, exhausted worker, incomplete output, changed runtime or unavailable lock stops the diagnostic with exit 2. Require full verification and resolve the failure before retrying.

On disagreement discard the generation, disable reuse and create `quarantine` before recording `incident.json`. Even an interrupted incident write blocks another comparison. Preserve that directory and the two exact revisions. Inspect which input bindings or artifacts changed, reconstruct the direct and transitive edges and compare the affected files with fresh compilation. Reproduce the cause, add a regression and independently review the correction before retiring quarantine. The [controls](../../tests/test_invalidation.py) exercise a lost transitive edge, corrupt output, interrupted scans, changed policy, conflicting workers and atomic invalidation across cyclic imports.

## Deterministic CPython 3.10 artifact encoding

CPython 3.10 may marshal string frozenset constants in hash-dependent order. The
compile-only worker therefore uses a legacy-only canonical encoding on exactly
Python 3.10: code constants are recursively tagged, ordered tuples retain their
order, frozensets use a distinct tag and sort their tagged members, and leaf
values are tagged marshal-v2 bytes. Nested code objects retain all metadata while
their constants are replaced only for this diagnostic artifact. The encoding is
injective over the supported constant forms and is never unmarshaled or executed.

Python 3.11 and newer retain the native marshal.version artifact, including
slice constants. This compatibility encoding changes only diagnostic byte
comparison; it does not change source execution, runtime binding, resource
limits, exact artifact comparison, clean compilation, selective-vs-clean
agreement, quarantine, or any mandatory verification gate.
