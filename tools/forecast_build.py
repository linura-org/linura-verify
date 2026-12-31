"""Advisory offline check of the next two squash trees combined. Run from trusted main only."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import forecast_queue, native, predict_build, predict_integration  # noqa: E402
from tools.repository import require  # noqa: E402

# Covers the entire offline check, including design before the native sample.
CHECK_TIMEOUT_SECONDS = 25 * 60


def sandbox(source, temp):
    _, _, archive = native.lean_pin()
    rustup = shutil.which("rustup")
    require(rustup is not None, "missing rustup")
    rust = Path(os.environ.get("RUSTUP_HOME", Path.home() / ".rustup")).resolve()
    toolchain = native.rust_pin() + "-" + native.HOST
    for name in ("lean-toolchain", "tools/lean-linux.sha256", "rust-toolchain.toml"):
        require((source / name).read_bytes() == (native.ROOT / name).read_bytes(), "forecast pin change")
    # Use only the system runtime, compiler pins, read-only snapshot and
    # disposable scratch. Do not mount the checkout, runner home or sockets.
    return [
        "/usr/bin/bwrap", "--unshare-all", "--unshare-user", "--unshare-net", "--disable-userns",
        "--die-with-parent", "--new-session", "--clearenv", "--cap-drop", "ALL",
        "--ro-bind", "/usr", "/usr", "--symlink", "usr/bin", "/bin",
        "--symlink", "usr/lib", "/lib", "--symlink", "usr/lib64", "/lib64",
        # On Ubuntu /usr/bin/cc resolves through /etc/alternatives. Supply
        # only this link in the private root, keeping the host's /etc hidden.
        "--symlink", "/usr/bin/gcc", "/etc/alternatives/cc",
        "--ro-bind", "/etc/ld.so.cache", "/etc/ld.so.cache", "--proc", "/proc", "--dev", "/dev",
        "--ro-bind", source, "/work", "--bind", temp, "/tmp", "--chdir", "/work",
        "--ro-bind", rustup, "/tools/rustup",
        "--ro-bind", rust / "toolchains" / toolchain, "/rust/toolchains/" + toolchain,
        "--ro-bind", rust / "settings.toml", "/rust/settings.toml",
        "--ro-bind", native.archive_path(archive), "/home/check/.cache/linura-verify/" + archive,
        "--setenv", "HOME", "/home/check", "--setenv", "PATH", "/tools:/usr/bin:/bin",
        "--setenv", "RUSTUP_HOME", "/rust", "--setenv", "RUSTUP_AUTO_INSTALL", "0",
        "--setenv", "LANG", "C.UTF-8", "--setenv", "CARGO_NET_OFFLINE", "true",
        "--", "/usr/bin/make", "check",
    ]


def run(base, repository, rows):
    """Build the combined prefix, independent of later conflicts, with no evidence publication."""
    if len(rows) < 2:
        return dict(status="no_pair", advisory_only=True)
    prefix = forecast_queue.forecast(base, repository, rows[:2])
    if prefix["status"] != "predicted":
        return prefix
    queue = prefix["queue"]
    pins = [(str(row["number"]), row["ref"], row["commit"]) for row in queue["candidates"]]
    with TemporaryDirectory(prefix="forecast-") as directory:
        root = Path(directory).resolve()
        source, temp = root / "source", root / "scratch"
        temp.mkdir(mode=0o700)
        args = native.ROOT, ("refs/remotes/origin/main", base), pins, source
        before = predict_build.snapshot(*args)
        require(before["tree"] == prefix["steps"][-1]["tree"], "prediction drift")
        # No candidate output is interpreted or forwarded as Actions commands.
        subprocess.run(sandbox(source, temp), env={}, cwd="/", stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       timeout=CHECK_TIMEOUT_SECONDS, check=True)
        after = predict_build.snapshot(*args, verify=before["prediction"])
        require(after["tree"] == before["tree"] and after["status"] == "unchanged", "changed snapshot")
        return dict(status="build_completed", advisory_only=True, tree=after["tree"],
                    prediction=before["prediction"], queue=queue)


if __name__ == "__main__":
    try:
        report = run(sys.argv[1], sys.argv[2], json.load(sys.stdin))
    except (OSError, ValueError, predict_integration.Blocked, subprocess.SubprocessError):
        sys.exit("Predictive build failed or unavailable. Discard its results.")
    print(json.dumps(report, sort_keys=True))
    if report["status"] == "blocked":
        print("::warning::The next FIFO pair cannot be built. Inspect the forecast.")
