"""Bound the seven Cargo operations in the offline native suite."""

from hashlib import sha256
from pathlib import Path

from tools import storage
from tools.benchmark import phase
from tools.repository import require

COMMANDS = {
    "metadata": ("cargo", "metadata", "--format-version", "1", "--frozen"),
    "fmt": ("cargo", "fmt", "--all", "--", "--check"),
    "clippy": ("cargo", "clippy", "--frozen", "--workspace", "--all-targets", "--", "-D", "warnings"),
    "test.debug": ("cargo", "test", "--workspace", "--frozen"),
    "build.debug": ("cargo", "build", "--workspace", "--frozen"),
    "test.release": ("cargo", "test", "--workspace", "--frozen", "--release"),
    "build.release": ("cargo", "build", "--workspace", "--frozen", "--release"),
}
PHASES = tuple(COMMANDS)
MAX_FINGERPRINT_INPUTS = 256
MAX_INPUT_BYTES = 1024 * 1024


def input_fingerprint(root):
    """Hash the staged workspace manifests, configuration and source bytes."""
    root = Path(root).absolute()
    paths = [root / name for name in ("Cargo.toml", "Cargo.lock", "rust-toolchain.toml")]
    crates = root / "crates"
    require(crates.is_dir() and crates.resolve() == crates, "invalid Cargo source tree")
    for path in crates.rglob("*"):
        require(not path.is_symlink(), "redirected Cargo input")
        if path.suffix in (".rs", ".toml"):
            paths.append(path)
            require(len(paths) <= MAX_FINGERPRINT_INPUTS, "too many Cargo fingerprint inputs")
    digest = sha256()
    for path in sorted(paths):
        relative = path.relative_to(root).as_posix().encode("utf-8")
        data = storage.read_regular(path, MAX_INPUT_BYTES, "Cargo fingerprint input")
        require(len(data) <= MAX_INPUT_BYTES, "oversized Cargo fingerprint input")
        digest.update(len(relative).to_bytes(4, "big"))
        digest.update(relative)
        digest.update(len(data).to_bytes(8, "big"))
        digest.update(data)
    return digest.hexdigest()


def validate_environment(environment, out):
    require(type(environment) is dict and environment.get("CARGO_NET_OFFLINE") == "true",
            "Cargo network access is not disabled")
    for name, folder in (("CARGO_HOME", "cargo"), ("CARGO_TARGET_DIR", "target")):
        path = out / folder
        require(environment.get(name) == str(path) and path.resolve() == path,
                f"expected isolated {name}")


def validate_records(records, fingerprint):
    """Check actual I1 measurements, including the first and only repetition."""
    require(type(fingerprint) is str and len(fingerprint) == 64
            and all(c in "0123456789abcdef" for c in fingerprint), "invalid Cargo fingerprint")
    require(type(records) is list and len(records) == len(PHASES), "incomplete Cargo phase inventory")
    for name, row in zip(PHASES, records):
        require(type(row) is dict and row.get("phase") == "cargo." + name
                and row.get("outcome") == "completed", "incomplete or reordered Cargo phase")
        details = row.get("details")
        require(type(details) is dict and details.get("offline") is True
                and details == dict(command=list(COMMANDS[name]), offline=True, fingerprint=fingerprint),
                "Cargo phase scope changed")


class Inventory:
    """One native run, with the original bounded subprocess runner and I1 clock."""

    def __init__(self, checkout, root, env, run):
        self.root, self.env, self.run = root, env, run
        self.fingerprint = input_fingerprint(checkout)
        self.records = []

    def check_scope(self):
        validate_environment(self.env, self.root.parent)
        require(input_fingerprint(self.root) == self.fingerprint, "Cargo inputs changed")

    def execute(self, name):
        index = len(self.records)
        require(index < len(PHASES) and name == PHASES[index]
                and (not index or self.records[-1]["outcome"] == "completed"), "unexpected Cargo phase")
        command = COMMANDS[name]
        label = "cargo." + name
        with phase(label, command=list(command), offline=True, fingerprint=self.fingerprint) as details:
            record = dict(phase=label, outcome="failed", details=details)
            self.records.append(record)
            self.check_scope()
            result = self.run(*command, limit=1024 * 1024 if name == "metadata" else None)
            self.check_scope()
        record["outcome"] = "completed"
        return result

    def complete(self):
        self.check_scope()
        validate_records(self.records, self.fingerprint)
