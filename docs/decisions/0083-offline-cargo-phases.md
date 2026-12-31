# 0083 - Bind offline Cargo phase evidence

The native check already runs Cargo with a pinned toolchain and CARGO_NET_OFFLINE=true, but a successful command sequence alone does not establish that the expected offline build was observed. A missing, reordered or stale command can otherwise look like a green check.

The boundary records seven phases in a fixed order: frozen metadata, format, clippy, debug test/build and release test/build. Each phase binds its command, an input fingerprint over the manifest, lockfile, toolchain and crate sources, and the explicit offline environment. The phase wrapper preserves the existing command result and benchmark timing; a completed run is accepted only when the complete inventory is present. A failed, timed-out or interrupted command remains a failed native check and cannot be converted into a completed inventory.

The fingerprint is diagnostic scope, not a proof of compiler behavior or a release qualification. It does not measure aggregate memory or establish a production budget. The existing native checks, CI and qualification controls remain separate evidence.
