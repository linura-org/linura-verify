"""Build the S0.3 fixtures. Only the explicit bootstrap command may download tools."""

from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import re
import selectors
import shutil
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from examples import check_design  # noqa: E402
from tools import repository  # noqa: E402

HOST = "x86_64-unknown-linux-gnu"
CORPUS_BYTES = 2 * 256 * 256
PACKAGE = "arithmetic-fixtures"
MAX_ARCHIVE = 1024 * 1024 * 1024


def pins():
    manifest = (ROOT / "rust-toolchain.toml").read_text(encoding="ascii")
    rust = re.fullmatch(r'\[toolchain\]\nchannel = "(\d+\.\d+\.\d+)"\nprofile = "minimal"\n'
                        r'components = \["clippy", "rustfmt"\]\n', manifest)
    lean = re.fullmatch(r"leanprover/lean4:v(\d+\.\d+\.\d+)\n",
                        (ROOT / "lean-toolchain").read_text(encoding="ascii"))
    if not rust or not lean:
        raise ValueError("Expected exact Rust and Lean releases")
    digest, archive = (ROOT / "tools/lean-linux.sha256").read_text(encoding="ascii").split()
    if not re.fullmatch("[a-f0-9]{64}", digest) or archive != f"lean-{lean[1]}-linux.tar.zst":
        raise ValueError("Lean archive pin does not match lean-toolchain")
    return rust[1], lean[1], digest, archive


def archive_path(archive):
    return Path.home() / ".cache" / "linura-verify" / archive


def verify_archive(path, digest, copy=None):
    """Hash the exact stream staged for extraction, including on a warm cache."""
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"Missing regular archive {path}. Run make bootstrap.")
    checksum = sha256()
    size = 0
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            size += len(block)
            if size > MAX_ARCHIVE:
                raise ValueError("Lean archive exceeds the download limit")
            checksum.update(block)
            if copy is not None:
                copy.write(block)
    if checksum.hexdigest() != digest:
        raise ValueError(f"Lean archive checksum mismatch at {path}. Move it aside and run make bootstrap.")


def bootstrap():
    rust, lean, digest, archive = pins()
    subprocess.run(["rustup", "toolchain", "install", f"{rust}-{HOST}", "--profile", "minimal",
                    "--component", "clippy,rustfmt", "--no-self-update"], check=True, timeout=600)
    dest = archive_path(archive)
    if dest.exists() or dest.is_symlink():
        verify_archive(dest, digest)
        print(f"Verified cached archive {dest}")
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=dest.parent) as tmp:
        url = f"https://github.com/leanprover/lean4/releases/download/v{lean}/{archive}"
        subprocess.run(["curl", "-q", "--proto", "=https", "-fsSL", "--retry", "3",
                        "--max-filesize", str(MAX_ARCHIVE), "--connect-timeout", "30",
                        "--output", archive, url], cwd=tmp, check=True, timeout=600)
        download = Path(tmp) / archive
        verify_archive(download, digest)
        download.replace(dest)


def extract_lean(out, lean, digest, archive):
    staged = out / archive
    with staged.open("xb") as copy:
        verify_archive(archive_path(archive), digest, copy)
    subprocess.run(["tar", "--zstd", "-xf", archive, "--no-same-owner"], cwd=out,
                   env={"PATH": "/usr/bin:/bin"}, check=True, timeout=180)
    staged.unlink()
    return out / f"lean-{lean}-linux" / "bin" / "lean"


def rust_tools(rust):
    toolchain = f"{rust}-{HOST}"
    if not shutil.which("rustup"):
        raise ValueError("Missing rustup. Install rustup and run make bootstrap first.")
    env = dict(os.environ, RUSTUP_AUTO_INSTALL="0")
    installed = subprocess.check_output(["rustup", "toolchain", "list"], text=True, cwd="/",
                                        env=env, timeout=30)
    if toolchain not in {line.split()[0] for line in installed.splitlines() if line.strip()}:
        raise ValueError(f"Missing {toolchain}. Run make bootstrap first.")
    rustc = subprocess.check_output(["rustup", "which", "--toolchain", toolchain, "rustc"],
                                    text=True, cwd="/", env=env, timeout=30).strip()
    rust_bin = Path(rustc).parent
    for tool in ("cargo", "rustc", "rustfmt", "cargo-fmt", "cargo-clippy", "clippy-driver"):
        if not (rust_bin / tool).is_file() or not os.access(rust_bin / tool, os.X_OK):
            raise ValueError(f"Missing {tool} in {toolchain}. Run make bootstrap first.")
    return rust_bin


def stage_sources(out):
    """Keep Cargo away from the checkout's ancestor config and local build products."""
    root = out / "source"
    for parent in (ROOT, *root.parents):
        for name in ("config", "config.toml"):
            config = parent / ".cargo" / name
            if config.exists() or config.is_symlink():
                raise ValueError(f"Unreviewed Cargo configuration: {config}")
    fixture = Path("contracts/arithmetic-v1.json")
    paths = [Path("Cargo.toml"), Path("Cargo.lock"), fixture]
    for folder in ("crates", "lean"):
        paths.extend(path.relative_to(ROOT) for path in (ROOT / folder).rglob("*")
                     if path.suffix in {".rs", ".toml", ".lean"})
    for relative in sorted(paths):
        src = ROOT / relative
        if not src.is_file() or src.resolve() != src:
            raise ValueError(f"Expected a regular source file: {relative}")
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, target)
    # Check the actual staged bytes before JSON decoding can normalize keys or numbers.
    repository.read_json(root / fixture, integer_only=True)
    return root


def check_corpus(name, data):
    if len(data) != CORPUS_BYTES:
        raise ValueError(f"{name} returned {len(data)} bytes, expected {CORPUS_BYTES}")
    for i, value in enumerate(data):
        pair, operation = divmod(i, 2)
        a, b = divmod(pair, 256)
        oracle = (check_design.credit, check_design.remaining)[operation]
        expected = oracle(a, b)
        if value != expected:
            raise ValueError(f"{name} {oracle.__name__}({a}, {b}) returned {value}, expected {expected}")
    print(f"{name} matched 65536 pairs per function. SHA-256 {sha256(data).hexdigest()}", flush=True)


def check_workspace(metadata, root):
    packages = metadata["packages"]
    if len(packages) != 1:
        raise ValueError("Unexpected workspace packages")
    package = packages[0]
    crate = root / "crates" / PACKAGE
    if (package["name"] != PACKAGE or package["source"] is not None or package["dependencies"]
            or package["edition"] != "2024" or package["publish"] != []
            or Path(package["manifest_path"]) != crate / "Cargo.toml"
            or len(package["targets"]) != 1):
        raise ValueError("Unexpected workspace inputs. Review dependencies and build targets.")
    target = package["targets"][0]
    if (target["kind"] != ["bin"] or target["name"] != PACKAGE or target["test"] is not True
            or target["edition"] != "2024" or target.get("required-features")
            or Path(target["src_path"]) != crate / "src/main.rs"):
        raise ValueError("Unexpected fixture entry point or disabled tests")


def run_tool(args, *, env, cwd, limit=None, timeout=120):
    """Drain binary stdout under a single deadline and stop the process group on failure."""
    print("+", *args, flush=True)
    deadline = monotonic() + timeout
    output = bytearray()
    with subprocess.Popen(args, cwd=cwd, env=env, start_new_session=True, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE if limit is not None else None) as process:
        try:
            if process.stdout is not None:
                with selectors.DefaultSelector() as selector:
                    selector.register(process.stdout, selectors.EVENT_READ)
                    while True:
                        left = deadline - monotonic()
                        if left <= 0 or not selector.select(left):
                            raise subprocess.TimeoutExpired(args, timeout)
                        block = os.read(process.stdout.fileno(), min(65536, limit + 1 - len(output)))
                        if not block:
                            break
                        if len(output) + len(block) > limit:
                            raise ValueError(f"{args[0]} exceeded {limit} output bytes")
                        output.extend(block)
            status = process.wait(timeout=max(0, deadline - monotonic()))
            if status:
                raise subprocess.CalledProcessError(status, args)
        except BaseException:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            raise
    return bytes(output)


def replay(compiler, env, root, out):
    """Pass only the proof data into a fresh build of the consumer modules."""
    source = root / "lean"
    flags = [compiler, "-DwarningAsError=true"]
    run_tool([*flags, "-o", out / "ProofData.olean", "ProofData.lean"], env=env, cwd=source)
    run_tool([*flags, "ProofExport.lean"], env=env, cwd=source)
    packet = source / "proofs.json"
    if packet.is_symlink() or not packet.is_file() or not 0 < packet.stat().st_size <= 2**20:
        raise ValueError("Missing or oversized M0 proof packet")
    clean = out / "consumer"
    clean.mkdir()
    packet.replace(clean / "proofs.json")
    clean_env = dict(env, LEAN_PATH=str(clean), HOME=str(clean), TMPDIR=str(clean))
    for module in ("M0", "M0Claims", "Arithmetic", "ArithmeticModels", "ProofData",
                   "ProofReplay", "ReplayTests"):
        path = f"{module}.lean"
        shutil.copyfile(source / path, clean / path)
        run_tool([*flags, "-o", f"{module}.olean", path], env=clean_env, cwd=clean)


def check():
    rust, lean, digest, archive = pins()
    rust_bin = rust_tools(rust)
    with TemporaryDirectory(prefix="linura-verify-") as work:
        out = Path(work).resolve()
        root = stage_sources(out)
        compiler = extract_lean(out, lean, digest, archive)
        env = {"PATH": f"{rust_bin}:/usr/bin:/bin", "HOME": work, "TMPDIR": work,
               "CARGO_HOME": str(out / "cargo"), "CARGO_TARGET_DIR": str(out / "target"),
               "CARGO_NET_OFFLINE": "true", "LEAN_PATH": work, "LANG": "C.UTF-8"}

        def run(*args, limit=None, cwd=root):
            return run_tool(args, env=env, cwd=cwd, limit=limit)

        for tool, expected in (("rustc", f"rustc {rust} "), ("cargo", f"cargo {rust} "),
                               (compiler, f"Lean (version {lean},")):
            actual = run(tool, "--version", limit=4096).decode().strip()
            print(actual, flush=True)
            if not actual.startswith(expected):
                raise ValueError(f"Unexpected compiler version, expected {expected}")
        run("rustc", "-vV")
        check_workspace(json.loads(run("cargo", "metadata", "--format-version", "1",
                                       "--frozen", limit=1024 * 1024)), root)
        run("cargo", "fmt", "--all", "--", "--check")
        run("cargo", "clippy", "--frozen", "--workspace", "--all-targets", "--", "-D", "warnings")
        for profile in ("debug", "release"):
            flags = ["--release"] if profile == "release" else []
            run("cargo", "test", "--workspace", "--frozen", *flags)
            run("cargo", "build", "--workspace", "--frozen", *flags)
            binary = out / "target" / profile / PACKAGE
            check_corpus(f"Rust {profile}", run(binary, limit=CORPUS_BYTES))

        for module in ("Arithmetic", "M0", "M0Claims", "ArithmeticModels",
                       "ArithmeticProofs", "M0Tests", "ModelFixtures"):
            run(compiler, "-DwarningAsError=true", "-o", out / f"{module}.olean",
                f"{module}.lean", cwd=root / "lean")
        run(compiler, "-DwarningAsError=true", "--run", "FixtureTests.lean", cwd=root / "lean")
        check_corpus("Lean", run(compiler, "-DwarningAsError=true", "--run", "Corpus.lean",
                                 cwd=root / "lean", limit=CORPUS_BYTES))
        replay(compiler, env, root, out)


if __name__ == "__main__":
    try:
        if platform.system() != "Linux" or platform.machine() != "x86_64":
            raise ValueError("The initial toolchain target is Linux x86-64. Use WSL2 on Windows.")
        if sys.argv[1:] == ["bootstrap"]:
            bootstrap()
        elif sys.argv[1:] == ["check"]:
            check()
        else:
            raise ValueError("Expected bootstrap or check")
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        sys.exit(f"Native build failed: {exc}")
