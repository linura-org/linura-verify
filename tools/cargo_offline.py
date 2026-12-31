"""Validate the bounded, offline Cargo phase inventory used by native checks."""

from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path

from tools.repository import require

PHASES = (
    "metadata",
    "fmt",
    "clippy",
    "test.debug",
    "build.debug",
    "test.release",
    "build.release",
)
MAX_FINGERPRINT_INPUTS = 256


def input_fingerprint(root):
    """Bind Cargo to the manifest, lockfile, toolchain and crate sources."""
    root = Path(root).resolve()
    paths = [root / name for name in ("Cargo.toml", "Cargo.lock", "rust-toolchain.toml")]
    paths += sorted((root / "crates").rglob("*.rs"))
    require(len(paths) <= MAX_FINGERPRINT_INPUTS, "too many Cargo fingerprint inputs")
    digest = sha256()
    for path in paths:
        require(path.resolve().is_relative_to(root) and path.is_file() and not path.is_symlink(),
                "invalid Cargo fingerprint input")
        relative = path.relative_to(root).as_posix().encode("utf-8")
        data = path.read_bytes()
        digest.update(len(relative).to_bytes(4, "big"))
        digest.update(relative)
        digest.update(len(data).to_bytes(8, "big"))
        digest.update(data)
    return digest.hexdigest()


def validate_environment(environment):
    require(type(environment) is dict and environment.get("CARGO_NET_OFFLINE") == "true",
            "Cargo network access is not disabled")
    for name in ("CARGO_HOME", "CARGO_TARGET_DIR"):
        value = environment.get(name)
        require(type(value) is str and Path(value).is_absolute(), f"missing absolute {name}")
    require(environment["CARGO_HOME"] != environment["CARGO_TARGET_DIR"],
            "Cargo cache and target directories must be distinct")


def validate_records(records, fingerprint):
    """Reject missing, repeated, failed or differently-scoped Cargo phases."""
    require(type(fingerprint) is str and len(fingerprint) == 64
            and all(c in "0123456789abcdef" for c in fingerprint), "invalid Cargo fingerprint")
    require(type(records) is list and len(records) == len(PHASES), "incomplete Cargo phase inventory")
    seen = set()
    for row in records:
        require(type(row) is dict and row.get("phase") in PHASES, "unknown Cargo phase")
        name = row["phase"]
        require(name not in seen and row.get("outcome") == "completed", "incomplete Cargo phase")
        require(row.get("offline") is True and row.get("fingerprint") == fingerprint,
                "Cargo phase scope changed")
        command = row.get("command")
        require(type(command) is list and command and all(type(item) is str for item in command),
                "missing Cargo command")
        seen.add(name)
    require(tuple(row["phase"] for row in records) == PHASES, "Cargo phases out of order")


@contextmanager
def phase(name, measure, *, command, fingerprint, environment):
    """Annotate one Cargo command without changing its exception or result."""
    validate_environment(environment)
    require(name in PHASES and type(command) is list and all(type(item) is str for item in command),
            "invalid Cargo phase command")
    with measure("cargo." + name, cargo_phase=name, command=command, offline=True,
                 fingerprint=fingerprint):
        yield
