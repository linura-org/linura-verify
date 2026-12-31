# 0035 · Compare selective and full replay on a Rust call graph

## Question

Does skipping unaffected callers save time after accounting for dependency discovery, invalidation and recovery? [Q14](../../ROADMAP.md#selective-replay) already compares R0 admission outcomes and [I2](0014-dependency-scaling.md) measures synthetic graphs. This experiment runs the same [selector](../../tools/incremental.py) on actual Rust calls and compares the resulting A4 lowering checks.

## Workload and changes

The reviewed [relay crate](../../profiles/relay/lib.rs) has two selected exports. Its helper modules are public as well. Both `charge::net` and `refund::net` call a shared byte difference function with opposite argument orders. Only the charge path calls an identity function first. The pinned Rust front end checks every staged version. The [driver](../../tools/graph_checks.py) starts each of the three edits from a newly checked baseline. The edits preserve the intended arithmetic and change the compiled table. Import removal means removing a direct call edge. A4 still excludes Rust `use` declarations.

| Step | Change | Expected selective work |
| --- | --- | --- |
| `private` | Change addition of zero to subtraction of zero in the identity helper. | Recheck charge. |
| `fallback` | Delete the reverse edges for that helper in the retained index. | Rebuild both closures despite identical source. |
| `shared` | Add zero after the shared subtraction. | Recheck both callers. |
| `remove` | Remove the call to the identity helper. | Recheck charge without the removed import. |
| `stale` | Supply the earlier charge image against the shorter table. | Require kernel rejection on charge, no partial inventory and no reusable generation. |
| `repair` | Rebuild the correct image after refusal. | Replay both callers and reproduce the observation from `remove`. |
| `detached` | Change the definition of the now unused identity helper. | Reuse both checked closures and rebuild the observation for the changed crate. |

## Comparing the paths

[Preparation](../../tools/graph_replay.py) resolves the entire crate through [A4](0019-rust-extraction.md). Each declaration binds its defining file and ordered calls. The graph also includes the profile, ordered roots, module inventory, checker, compiler configuration and any supplied image. The complete observation commits to the entire current extraction, including disconnected definitions. The selector follows reverse edges in both generations and checks its hint against a freshly built index.

Each selected export receives its own closed table in local dependency order. A table includes every transitive callee and preserves argument slots, repeated calls and names. Two selected callers with a common dependency check that dependency twice. Renumbering an unrelated part of the crate cannot shift local indices.

The [restricted worker](../../lean/GraphReplay.lean) renders each image or takes the exact image under test. It uses the [same proof constructor](../../lean/A4Check.lean) as single-table A4. Each kernel check starts from a clean declaration environment. The worker writes the exact packet and complete inventory only after every check succeeds. The designated rejection must identify the precise table and kernel error with both outputs empty. Timeout, interruption, unexpected diagnostics and malformed or partial inventories fail the experiment.

The full path extracts the current crate again and starts a fresh worker with every requested root and no prior rows. The comparison requires byte equality of the complete successful observations, including ordered tables, images, axioms, status and reasons. Both paths must agree on the root and reason for a withheld check. A disagreement disables the trial. A lost or corrupted index forces full work. Earlier images used to challenge the checker cannot supply a finding.

## Read the measurements

Run `make check` with the [pinned tools](../../CONTRIBUTING.md#local-checks). Each `Graph replay` line reports work, wall times in nanoseconds and whether selective time including invalidation exceeded full time. `Graph totals` names regressions and sums the seven steps above, including the refusal, fallback and repair. Retain slower cases. A saved table check can still require starting a fresh Lean process. The comparison always runs selective first and operating system caches are uncontrolled. Use [repeated measurements](0013-replay-measurements.md) before drawing performance conclusions.

- `graph.<step>.invalidation` includes selective extraction, rebuilding the index, comparing generations and choosing work.
- `graph.<step>.selective` includes the remaining selected work and observation reconstruction. Add invalidation to obtain the selective cost.
- `graph.<step>.full` includes fresh extraction and checking. Each mode records selected and reused roots, attempted tables in order, submitted function count, worker count, packet size, decision, reasons and observation digest. Rejection can stop a batch before all submitted tables are attempted.
- `graph.<step>` also includes the differential comparison. The enclosing `graph` phase includes all three baseline seeds and shared Rust preparation. The common A4 module build is outside it.

Run `python3 -I -B -m unittest discover -s tests -p test_graph_replay.py` for the [adapter, disagreement and measurement controls](../../tests/test_graph_replay.py). These tests use a substitute worker. The full native check runs the real kernel.

[Topology-matched I2 controls](0096-paired-graph.md) run after the A4 scenarios within the enclosing graph phase. The seven-step totals above continue to exclude these controls.

## Limits

The theorem starts at the decoded A4 table. It establishes image binding and preservation under F2 semantics. The Rust front end, resolution, slicing and reindexing, renderer, host, kernel and comparison code remain common dependencies. Neither agreement nor the test workload proves general source equivalence, production latency or release qualification. No stored results enter this experiment. Public replay continues to check the full request.
