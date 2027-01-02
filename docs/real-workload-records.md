# Real workload measurement records

Use this I1 record for [X2 workload studies](research.md#experiment-record). Keep the measured inputs and all failed attempts when comparing results.

Run [the offline benchmark](decisions/0013-replay-measurements.md) on a stable, reviewed checkout. Retain the revision, complete log, command and exit status. Only after a successful run, copy the JSON portion of **one** `I1 sample` line, including its `run` field, into a regular UTF-8 file outside the checkout. Omit the line prefix. The reader accepts up to 1 MiB, 32 nesting levels, strings up to 65,536 bytes and integer numbers. Duplicate keys, redirects and special files are invalid.

    python3 -I -B tools/real_workload.py ../sample.json .

The [reader](../tools/real_workload.py) uses the current I1 workload fingerprint and single-run validator. The argument names the measured checkout. The checkout running the reader must have the same I1 inputs. Use the same reviewed revision for both. The reader checks the toolchain pins, cold replay scope and ten successful Q14 trials, including each selective callback and its full counterpart. It also checks the reason and actual kernel calls for all four negative controls and compares the plan digest and graph size across repetitions of the same request. The source inventory must fit within 1,024 regular files and 64 MiB in total. If either limit is exceeded, discard the entire comparison. Read the [decision record](decisions/0086-real-workload-records.md) for exact scope and limits.

Every Q14 control runs serially. Successful Q14 trials record two workers when the enclosing benchmark has at least two slots and one otherwise. The reader checks those counts against the recorded CPU capacity.

Both trace rows must match the sample’s recorded host and pinned toolchain. The reader can run on a different host. Live workers must also match the current host. H5 calibration still runs when reading a saved sample. Only the live benchmark prints a separate calibration line.

On success the command prints one `real-workload` line with sorted JSON keys. It retains the environment, run number, phase measurements and each phase's details as a sorted JSON string. CPU and elapsed nanoseconds come from the enclosing suite. Peak RSS is the largest individual process observation in KiB. Nested and concurrent phases overlap. A nonzero exit means discard the output.

These are consistency checks on reported observations. A copied or fabricated sample can pass them. Verify collection, exit status, host identity and tool provenance independently. No performance, proof or release decision follows from one record.
