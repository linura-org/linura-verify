# 0027 · Prove work and frame allocation bounds on F3

[Track D](../../ROADMAP.md#expansion-tracks) starts at the linked [F3 program](0021-scalar-lowering.md). Counting the serialized instructions once misses repeated calls. Adding the costs of both branches charges code that cannot run. A host timing sample can miss expensive inputs. D1 therefore checks an upper bound over every typed input, including executions that end in overflow or underflow.

## Units and execution

The [meter](../../lean/D1.lean) returns a count and an F3 result. Run it with either metric. Each count starts at zero with the caller's supplied frame. Counts accumulate over execution, including calls that fail.

| F3 operation | Work units | Logical frame units |
| --- | --- | --- |
| Push, load, arithmetic, comparison, empty argument frame | 1 | 0 |
| Pair an argument, store a local | 1 | 1 for the new slot |
| Invoke | 1 plus the callee's work | 1 activation plus the callee's units |
| Branch | 1 plus the selected arm | Selected arm's units |
| Sequence | Sum until the first fault | Sum until the first fault |

The continuation of a store also incurs its own cost. Block delimiters and the serialized return marker have no instruction of their own. Frame units are cumulative logical allocations. Operand stack storage, entry parameters, peak live slots, heap bytes, native stack depth, scheduling and deadlines remain outside this model.

`D1.sound` proves by induction on the typed instruction that the result equals `F3.exec` on the same initial frame and stack and that the count is at most `D1.ceiling`. The bound charges both parts of a sequence and takes a separate maximum per metric across branch arms. A fault can skip remaining work. Two maxima need not occur on the same execution. The [Lean tests](../../lean/D1Tests.lean) exercise a skipped failing call, an initializer fault that prevents a later overflow, and a call that overflows after constructing an argument frame.

## Replay the bounds

Run `make check` in the [prepared offline build](../../CONTRIBUTING.md#local-checks). Find the `D1 resources` line and compare the `subject` and `image` with `F3 lowering`. For the reviewed [scalar examples](../../profiles/a5/lib.rs), `advance` has bounds of 29 work units and 8 frame units. Both calls to `below` incur their own cost. Each call consumes two argument slots and one activation, followed by one store. The rest of the expression consumes no frame units.

The [driver](../../tools/d1.py) scans the rendered image, combining earlier entries' costs at call sites. It proposes a canonical JSON list of `[work, frames]` pairs in export order. The [restricted consumer](../../lean/D1Replay.lean) reconstructs the source proof and exact target binding and applies `D1.certify`. Its statement requires the proposed table to equal the structural calculation on every linked block in that same compilation. This exact comparison rules out accidentally reporting an unrelated or looser table. The usual kernel and transitive axiom checks apply. No candidate code executes.

Replay rejects a missing row, an altered component in each metric, noncanonical data and a renamed image with identical costs. A lowering proof alone cannot discharge the resource theorem. The Python report still relies on the reviewed extraction, codecs, checker environment, local driver and host. Changing the shared driver can change checker identity. Follow the [migration guide](0010-local-trust.md#migration-and-evaluation) before reusing prior evidence.

The [I1 budget command](0025-replay-budgets.md) can measure `d1.replay` and `d1.controls` separately. Those measurements describe checker overhead. No timing observation supplies proof of a model bound, and D1 gives no host resource guarantee or release authority.
