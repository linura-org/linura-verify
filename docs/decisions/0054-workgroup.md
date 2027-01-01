# 0054 · Check workgroup indices and a collective barrier on the CPU

> **Current cross-reference.** The [G1 launch rules](../../ROADMAP.md#identifier-inventory) govern this CPU simulation. [G2](0080-gather-numerics.md) checks the arithmetic after the gather.

## Decision

Start [track G](../../ROADMAP.md#expansion-tracks) with one typed, one-dimensional gather. A group of width `w` handles a tile of `w` values. Each output gets the value from the next lane in its tile, wrapping from lane `w - 1` to lane zero. The final tile uses an explicit padding value. Only indices inside the original input length produce outputs.

For input `[10, 11, 12, 13]`, width three and padding 41, the two shared tiles are `[10, 11, 12]` and `[13, 41, 41]`. The result is `[11, 12, 10, 41]`. With six output slots the last two remain unwritten. The right neighbour of 13 is a padded lane. Returning early from that lane could lose a needed shared value.

## Launch and memory model

The [Lean model](../../lean/Workgroup.lean) works over arbitrary payloads. Its input, output and per-group scratch storage are separate. Indices count elements. The following limits belong to this abstract profile.

- Width is positive and fits the declared per-group scratch count of at most 16 slots.
- Output capacity covers the input and is at most 256 elements.
- The group count is the smallest count covering the whole input, including zero groups for empty input. The product of width and group count is at most 256. The model uses natural numbers to check this product before executing any events. Even the padded global indices fit in eight bits. For example, 256 elements at width 15 would require 270 lanes and fail the launch check.

An event identifies a group, a local lane and one of two phases. At **arrival**, a lane reads the immutable input at `group * width + localId` when in range, or uses the pad value otherwise. It publishes the value to its own shared slot. At **release**, the lane reads its neighbour's shared slot. It writes its own output index only when active. Even padded lanes have both events. All events are atomic in one sequentially consistent order. No group can release a lane before all its own arrivals, regardless of which shared slot the lane will read. Other groups can lag or finish first.

The model checks a supplied schedule of at most 512 events. The first foreign lane, duplicate phase or premature release stops execution. An incomplete schedule also withholds the output. The driver reports distinct diagnostics for launch, schedule length, lane, duplication, barrier and completion errors. Only a complete successful run returns output slots.

## What Lean checks

| Result | Scope |
| --- | --- |
| `safe`, `peerBound`, `padded` | Each launched index fits the grid. Both scratch accesses stay in the same group's allocation. Active global writes fit the output, and inactive lanes stage the pad without reading global input. |
| `coverage`, `invert`, `unique` | Division and remainder give a launched owner for every input element. Different lanes cannot share a global index. |
| `invalidLaunch`, `mustWait` | Invalid launches fail before the first event. A missing arrival blocks every fresh release in the same group, including one reading an already populated slot. |
| `stepExact`, `preserved`, `sound` | Each successful transition satisfies the typed move relation. Every loaded slot contains its specified payload. Every released active lane stores the required value. Indices beyond the input stay unwritten. |
| `barrier`, `participation`, `completeEvents` | The prefix before any release includes every arrival in that group. A complete run uses each launched lane exactly once per phase, including padded lanes. |
| `scheduleExact` | A run succeeds exactly for a valid launch and bounded schedule containing exactly those events, with no duplicates and the required per-group order. Every such interleaving runs successfully. |
| `outputExact`, `scheduleIndependent` | For each output index the result is the specified neighbour value or an unwritten slot. Reordering events within the allowed constraints preserves every output. |

The [driver](../../lean/WorkgroupTests.lean) audits transitive axioms against the existing `propext` allowance. It also checks a concrete partial tile, a short scratch allocation and a release before a padded lane arrives even though the required neighbour has already arrived.

## Reproduce

Run `python3 -I -B examples/workgroup.py` for two schedules of the example above and three adverse controls. Run `make design` for the [CPU regressions](../../tests/test_workgroup.py) and `make check` with the pinned tools for Lean proofs and [independent comparison](../../tools/workgroup.py). No device setup is required.

The Python implementation tracks outstanding arrivals and releases using sets per group. It computes the answer by rotating padded slices. Lean receives only the launch and event list. The comparison checks the case number, first error or success, and every output slot including spare capacity.

The 1,772 trials cover every width and final tile size in the profile, empty launches, exact grid limits, reordered groups and explicit failure cases. For both a full and a partial three-lane tile, try all 720 permutations of the six events. Only the 36 orders with all arrivals before all releases pass for each tile. Across the complete corpus there are 382 successful runs, 1,372 barrier failures, 11 invalid launches and seven other schedule failures. The `g1.model` and `g1.schedules` measurements bind the same sources, inputs, counts and expected results.

## Limits

This is a CPU model. No claim connects it to GPU source, a compiler, generated instructions, a driver, hardware or a deployed launch. The proof assumes atomic visibility of the shared writes at the modeled barrier, disjoint storage and an externally supplied finite schedule. It establishes no weak-memory correspondence, fairness, progress, numerical accuracy or timing guarantee. The public consumers remain independent of this diagnostic. Registering the driver changes the pinned checker identity, so follow the [migration procedure](0010-local-trust.md#migration-and-evaluation) for policy-bound use.
