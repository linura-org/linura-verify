# Tooling test scheduling

I10 schedules group 1 of the [offline suite](offline-schedule.md). A worker count changes execution timing while the required test inventory stays fixed.

The [repository driver](../tools/repository.py) discovers the Python tests
once for `make test`, `make design`, `make check` and `make benchmark`.
The [scheduler](../tools/tooling_tests.py) assigns each top-level discovery
group to one worker. Tests in each module retain their order, module and
class fixtures. Larger groups by case count enter the queue first. The
coordinator prints the reports in discovery order. Output a test writes
directly to the console can interleave with other tests.

Linux uses at most three workers, subject to the same CPU affinity and
CPU and memory limits as the [native scheduler](offline-schedule.md). Set
`LINURA_VERIFY_JOBS=1` for serial execution or choose `2` or `3`.
Other platforms use the serial path. Each Linux worker inherits a snapshot
of discovery and can execute multiple groups. Tests must clean up process
state and use private workspaces. A dependency between test modules needs
an explicit fixture. These workers share the same OS identity.

The coordinator checks each started and finished test against the ordered
inventory and requires a successful unittest result for every group.
Duplicate names, split module fixtures, missing or reordered observations,
fixture errors, test failures and lost workers fail the run. Normal unittest
skips remain visible in the report. A skipped class or module setup
accounts only for the contiguous cases in that fixture at its position in
discovery. The summary distinguishes discovered cases from the number
that started. The skipped count follows unittest and includes one skip
per skipped setup.

The design examples start only after all reports pass. Native verification,
replay and trust audits retain their own gates. The tooling timings exclude
these later stages and cannot establish release qualification or end-to-end
throughput.

To compare both modes on the same checkout, run

```sh
LINURA_VERIFY_JOBS=1 make design
LINURA_VERIFY_JOBS=3 make design
```

Compare ordered test identifiers, outcomes and skips as well as elapsed time.
A single pair of runs provides no distribution or tail latency estimate.
