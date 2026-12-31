# 0087 - Compare compiled and restored artifacts by bytes

A restored build object cannot be treated as equivalent because its manifest or identity matches a compiled object. The comparison must inspect the materialized files produced by the two independent paths.

This diagnostic tool inventories regular files under two distinct roots, rejects symlinks and unsupported modes, hashes every byte, records sizes and compares the complete path/mode/hash inventory. It refuses missing or extra files, changed bytes, changed modes and oversized artifacts. The output binds the exact inventory to one digest and reports only an observed equivalence for that pair of trees.

The result does not prove that the two builds used independent compilers, establish reproducibility of the entire checkout, or authorize cache reuse. It is separate from the pinned toolchain, source fingerprint, cold replay and qualification gates. Keep both roots and the exact build commands with the result.
