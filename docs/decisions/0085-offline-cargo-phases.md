# 0085 - Account for offline Cargo phases

> **Current cross-reference.** I8 identifies the Cargo operations that [I1 measurements](0013-replay-measurements.md) must keep distinct.

The native fixture build already pins Rust, checks the workspace shape and compares both profile binaries against the arithmetic oracle. I1 needs to distinguish the cost of each Cargo command and reject a partial run even when every repetition omits the same command.

## Decision

Keep the existing order of frozen metadata, formatting, Clippy, debug test and build, then release test and build. A single inventory selects each argument vector. The native runner retains its subprocess deadline and 1 MiB metadata capture limit. Each invocation checks `CARGO_NET_OFFLINE=true` and the separate Cargo home and target paths under the fresh build directory. Timings include the scope checks around each command. A timeout, interrupt or failure propagates through the existing I1 recorder.

Compute a SHA-256 digest of sorted, length-prefixed relative names and bytes for the workspace manifest, lockfile, toolchain pin and the crate tree’s Rust and TOML inputs. These include the member manifest and rustfmt settings. Reject redirects, more than 256 inputs or any input larger than 1 MiB. Compare the staged fingerprint with the checkout before and after each command and at completion. I1 checks all seven measured rows against the checkout and exact argument vectors, including on the first repetition. Report no absolute build paths.

## Scope and checks

Run `python3 -I -B -m unittest discover -s tests -p test_cargo_offline.py` for staging, command, scope and failure controls. Run `make check` for the pinned suite. The inventory covers this dependency-free fixture. The offline setting constrains Cargo’s network behavior. CI separately isolates the network. The fingerprint observes inputs at check points and cannot attest to compiler behavior or concurrent changes between observations. These diagnostics grant no admission or release authority.
