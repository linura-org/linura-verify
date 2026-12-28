"""Build the S0.3 fixtures. Only the explicit bootstrap command may download tools."""

from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from examples import check_design  # noqa: E402

HOST = "x86_64-unknown-linux-gnu"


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


def lean_dir(version):
    return Path.home() / ".cache" / "linura-verify" / f"lean-{version}-linux"


def bootstrap():
    rust, lean, digest, archive = pins()
    subprocess.run(["rustup", "toolchain", "install", f"{rust}-{HOST}", "--profile", "minimal",
                    "--component", "clippy,rustfmt", "--no-self-update"], check=True)
    dest = lean_dir(lean)
    if dest.exists():
        print(f"Using existing Lean installation at {dest}")
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=dest.parent) as tmp:
        url = f"https://github.com/leanprover/lean4/releases/download/v{lean}/{archive}"
        subprocess.run(["curl", "--proto", "=https", "-fsSL", "--retry", "3",
                        "--output", archive, url], cwd=tmp, check=True)
        checksum = sha256()
        with (Path(tmp) / archive).open("rb") as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                checksum.update(block)
        if checksum.hexdigest() != digest:
            raise ValueError("Lean archive checksum mismatch")
        subprocess.run(["tar", "--zstd", "-xf", archive], cwd=tmp, check=True)
        (Path(tmp) / dest.name).rename(dest)


def tool_paths(rust, lean):
    toolchain = f"{rust}-{HOST}"
    compiler = lean_dir(lean) / "bin" / "lean"
    if not compiler.is_file() or not shutil.which("rustup"):
        raise ValueError("Missing build tools. Run make bootstrap on Linux x86-64 first.")
    installed = subprocess.check_output(["rustup", "toolchain", "list"], text=True, cwd="/")
    if toolchain not in {line.split()[0] for line in installed.splitlines() if line.strip()}:
        raise ValueError(f"Missing {toolchain}. Run make bootstrap first.")
    rustc = subprocess.check_output(["rustup", "which", "--toolchain", toolchain, "rustc"],
                                    text=True, cwd="/").strip()
    rust_bin = Path(rustc).parent
    for tool in ("cargo", "rustc", "rustfmt", "cargo-fmt", "cargo-clippy", "clippy-driver"):
        if not (rust_bin / tool).is_file():
            raise ValueError(f"Missing {tool} in {toolchain}. Run make bootstrap first.")
    return rust_bin, compiler


def check_corpus(name, data):
    if len(data) != 2 * 256 * 256:
        raise ValueError(f"{name} returned {len(data)} bytes, expected 131072")
    for i, value in enumerate(data):
        pair, operation = divmod(i, 2)
        a, b = divmod(pair, 256)
        oracle = (check_design.credit, check_design.remaining)[operation]
        expected = oracle(a, b)
        if value != expected:
            raise ValueError(f"{name} {oracle.__name__}({a}, {b}) returned {value}, expected {expected}")
    print(f"{name} matched 65536 pairs per function. SHA-256 {sha256(data).hexdigest()}", flush=True)


def check_workspace(metadata):
    packages = metadata["packages"]
    if (len(packages) != 1 or packages[0]["name"] != "arithmetic-fixtures"
            or packages[0]["source"] is not None or packages[0]["dependencies"]
            or packages[0]["edition"] != "2024" or packages[0]["publish"] != []
            or [target["kind"] for target in packages[0]["targets"]] != [["bin"]]):
        raise ValueError("Unexpected workspace inputs. Review dependencies and build targets.")


def check():
    rust, lean, _, _ = pins()
    rust_bin, compiler = tool_paths(rust, lean)
    with TemporaryDirectory(prefix="linura-verify-") as work:
        out = Path(work)
        env = {"PATH": f"{rust_bin}:/usr/bin:/bin", "HOME": work, "TMPDIR": work,
               "CARGO_HOME": str(out / "cargo"), "CARGO_TARGET_DIR": str(out / "target"),
               "CARGO_NET_OFFLINE": "true", "LEAN_PATH": work, "LANG": "C.UTF-8"}

        def run(*args, capture=False, cwd=ROOT):
            print("+", *args, flush=True)
            result = subprocess.run(args, env=env, check=True, cwd=cwd, timeout=120,
                                    stdout=subprocess.PIPE if capture else None)
            return result.stdout

        for tool, expected in (("rustc", f"rustc {rust} "), ("cargo", f"cargo {rust} "),
                               (compiler, f"Lean (version {lean},")):
            actual = run(tool, "--version", capture=True).decode().strip()
            print(actual, flush=True)
            if not actual.startswith(expected):
                raise ValueError(f"Unexpected compiler version, expected {expected}")
        run("rustc", "-vV")
        check_workspace(json.loads(run("cargo", "metadata", "--format-version", "1",
                                       "--frozen", capture=True)))
        run("cargo", "fmt", "--all", "--", "--check")
        run("cargo", "clippy", "--frozen", "--workspace", "--all-targets", "--", "-D", "warnings")
        for profile in ("debug", "release"):
            flags = ["--release"] if profile == "release" else []
            run("cargo", "test", "--workspace", "--frozen", *flags)
            run("cargo", "build", "--workspace", "--frozen", *flags)
            binary = out / "target" / profile / "arithmetic-fixtures"
            check_corpus(f"Rust {profile}", run(binary, capture=True))

        run(compiler, "-DwarningAsError=true", "-o", out / "Arithmetic.olean",
            "Arithmetic.lean", cwd=ROOT / "lean")
        check_corpus("Lean", run(compiler, "-DwarningAsError=true", "--run", "Corpus.lean",
                                 cwd=ROOT / "lean", capture=True))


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
