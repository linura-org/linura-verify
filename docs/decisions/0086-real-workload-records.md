# 0086 · Bind real replay workload records

> **Current cross-reference.** [X2](../../ROADMAP.md#identifier-inventory) uses these I1 records to distinguish the reviewed Rust workload from its synthetic controls.

An [I1 sample](0013-replay-measurements.md) can contain both R0 replay and synthetic scaling measurements. A plausible phase name alone cannot identify the real comparison. A second fingerprint computed over today's checkout could also be attached to a sample from an older checkout.

## Compare the reported work

The [diagnostic reader](../real-workload-records.md) requires the reported workload to equal the [benchmark](../../tools/benchmark.py) digest of the supplied checkout. It checks the harness checkout as well, because some validators read their local inputs. It rechecks the supplied workload before returning. Protect both trees throughout the comparison. Endpoint checks cannot detect a transient change restored between reads.

Keep the original source fingerprint and count as additional observations. They cover JSON contracts, Lean inputs, crate Rust and TOML, Rust profiles and Python tools. The reader limits this inventory to 512 regular files and 64 MiB total. The broader I1 digest also covers pins, examples, build inputs and selected documents.

**Capacity update after [ADR 0163](0163-whole-append.md).** The integrated inventory reached 516 inputs. The reader now accepts up to 1,024 regular files under the same aggregate 64 MiB limit. It retains the original sorted, length-prefixed digest over every path and byte. Excess files still fail the entire diagnostic. The [current procedure](../real-workload-records.md) applies to both old and new inventory sizes.

Require the existing I1 single-run checks and compare both cold packet identities and sizes with direct replay. Bind the R0 plan to planning and direct replay. For each successful trial in [Q14](../../tools/q14.py), require agreement, the same packet as cold replay, the expected kernel calls and both child callbacks with the trial's own plan digest. Check each partition of selected and reused roots, including complete reuse on an unchanged graph.

Check the four controls separately. Interruption stops after M0. Revocation and restoration under denial make no kernel calls. A false result must produce an unproved clause after the selective and clean attempts. Require the same plan digest and graph counts when a trial repeats the same request, including after clearing the index or restoring the shared contract. A matching pair of callback digests alone could otherwise describe a different trial.

## Interpret the result

The suite already encloses setup, nested operations and cleanup. Adding child durations again would overstate the measured cost. Preserve all phase observations and take totals directly from the suite. The [regressions](../../tests/test_real_workload.py) also change a checkout input without disturbing other phase checks, swap callback details and remove an entire required phase.

The reader checks supplied data without running a verifier. It cannot authenticate a report, establish independent replay or set a release budget. Qualification remains open.
