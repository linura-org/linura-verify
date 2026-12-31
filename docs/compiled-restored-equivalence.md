# Compiled/restored artifact equivalence

Compare two independently materialized artifact directories:

    python3 -I -B tools/artifact_equivalence.py compiled/ restored/

The command hashes every regular file and compares relative path, mode, size and bytes. It rejects symlinks, extra or missing files, unsupported modes, oversized files and the same directory supplied twice.

Use separate output roots and retain the exact build commands, revision, toolchain identity and source fingerprint. A successful result is a diagnostic observation for these two trees. It does not prove independent compilation, whole-checkout reproducibility, a speedup or release qualification.
