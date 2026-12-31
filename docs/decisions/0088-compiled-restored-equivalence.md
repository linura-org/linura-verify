# 0088 - Compare compiled and restored artifacts by bytes

A matching manifest can accompany incomplete or changed files. Inspect the materialized outputs of the two build paths before reporting a match.

The [comparator](../compiled-restored-equivalence.md) requires disjoint trees with bounded, nonempty inventories. Check each path component before traversing it. Reject aliases, special files and incomplete listings. Bound depth, entry count and total bytes separately from file count and individual file size. Compare the complete relative path, mode, size and SHA-256 inventory before summarizing the observed pair with one digest. Empty directories and zero-length placeholders are outside this diagnostic profile.

The operator controls the host and keeps both directories stable during the scan. Metadata checks catch some changes while reading. They cannot provide an atomic snapshot. Directory permissions, provenance and build independence require separate checks.

The result gives no permission to reuse cache bytes. Keep toolchain and source checks, cold replay and qualification independent. Retain the output trees and exact build commands for review.
