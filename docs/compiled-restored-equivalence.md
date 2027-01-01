# Compiled and restored artifact equivalence

For I11, check the exact artifacts before drawing conclusions about compilation reuse. The [fresh build comparison](duplicate-build-measurements.md) measures the cost separately.

Compare two independently materialized artifact directories on a trusted host.

    python3 -I -B tools/artifact_equivalence.py compiled/ restored/

Use distinct, nonoverlapping output trees. Protect both trees and their parent directories against concurrent changes throughout the comparison. The [inventory check](decisions/0088-compiled-restored-equivalence.md) reads the materialized files. A manifest alone cannot establish equivalence.

Each tree must have at least one regular file. Every file must be nonempty, singly linked, mode `0644` or `0755`, and at most 64 MiB. The limit per tree is 512 MiB of file contents, 4,096 files, 8,192 entries including subdirectories below the root and 32 levels including the filename. Empty directories, special files, symlinks in or above either root, and root paths containing `..` fail the comparison. Unreadable entries and traversal errors fail the command.

On success the command prints one `artifact-equivalence` line. The JSON summary includes the file count, total bytes and SHA-256 digest of the sorted inventory of relative paths, modes, sizes and content hashes. A difference or incomplete comparison exits unsuccessfully with no success record. Keep the two trees, exact build commands, revision, toolchain identity and source fingerprint with the observation.

A successful comparison applies only to those two trees. Independent compilation, whole-checkout reproducibility, speedup and release qualification require separate evidence.

Run the comparator regressions from the repository root.

    python3 -I -B -m unittest discover -s tests -p test_artifact_equivalence.py
