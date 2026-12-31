"""Compare two materialized build trees by their actual bytes and modes."""

from hashlib import sha256
import json
from pathlib import Path
import stat
import sys

FORMAT = "linura-verify.artifact-equivalence/v1"
MAX_FILES = 4096
MAX_FILE_BYTES = 64 * 1024 * 1024


def require(condition, message):
    if not condition:
        raise ValueError(message)


def inventory(root):
    root = Path(root).resolve()
    require(root.is_dir() and root.resolve() == root, "artifact root is not a directory")
    rows = []
    for path in root.rglob("*"):
        require(not path.is_symlink(), "artifact tree contains a symlink")
        if not path.is_file():
            continue
        relative = path.relative_to(root).as_posix()
        require(relative and not relative.startswith("../"), "invalid artifact path")
        mode = stat.S_IMODE(path.stat().st_mode)
        require(mode in (0o644, 0o755), "unsupported artifact mode")
        digest = sha256()
        size = 0
        with path.open("rb") as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                size += len(block)
                require(size <= MAX_FILE_BYTES, "oversized artifact")
                digest.update(block)
        rows.append(dict(path=relative, mode=f"{mode:04o}", size=size,
                         sha256=digest.hexdigest()))
        require(len(rows) <= MAX_FILES, "too many artifacts")
    return sorted(rows, key=lambda row: row["path"])


def compare(compiled, restored):
    compiled_root = Path(compiled).resolve()
    restored_root = Path(restored).resolve()
    require(compiled_root != restored_root, "compiled and restored roots must differ")
    left, right = inventory(compiled_root), inventory(restored_root)
    require(left == right, "compiled and restored artifacts differ")
    encoded = json.dumps(left, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return dict(format=FORMAT, equivalent=True, file_count=len(left),
                total_bytes=sum(row["size"] for row in left),
                inventory_sha256=sha256(encoded).hexdigest())


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 2:
        raise ValueError("usage: artifact_equivalence.py COMPILED_ROOT RESTORED_ROOT")
    result = compare(args[0], args[1])
    print("artifact-equivalence " + json.dumps(result, sort_keys=True))
    return result


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as exc:
        raise SystemExit(f"artifact equivalence failed: {exc}")
