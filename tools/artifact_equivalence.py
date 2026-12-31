"""Compare two materialized build trees by their actual bytes and modes."""

from hashlib import sha256
import json
import os
from pathlib import Path
import stat
import sys

FORMAT = "linura-verify.artifact-equivalence/v1"
MAX_FILES = 4096
MAX_ENTRIES = 8192
MAX_DEPTH = 32
MAX_TREE_BYTES = 512 * 1024 * 1024
MAX_FILE_BYTES = 64 * 1024 * 1024


def require(condition, message):
    if not condition:
        raise ValueError(message)


def _state(info):
    return (info.st_dev, info.st_ino, info.st_mode, info.st_nlink, info.st_size,
            info.st_ctime_ns, info.st_mtime_ns)


def _digest(path, info):
    def open_regular(name, flags):
        return os.open(name, flags | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))

    digest = sha256()
    remaining = info.st_size
    with open(path, "rb", opener=open_regular) as stream:
        require(_state(os.fstat(stream.fileno())) == _state(info), "artifact replaced before reading")
        while remaining:
            block = stream.read(min(1024 * 1024, remaining))
            require(block, "artifact truncated")
            digest.update(block)
            remaining -= len(block)
        require(not stream.read(1) and _state(os.fstat(stream.fileno())) == _state(info),
                "artifact changed while reading")
    return digest.hexdigest()


def _inventory(root, seen):
    root = Path(root).absolute()
    # Check components in order, before following any directory entry.
    require(".." not in root.parts, "ambiguous artifact root")
    for parent in reversed(root.parents):
        require(stat.S_ISDIR(parent.lstat().st_mode), "redirected artifact root")
    rows = []
    entries = total = 0

    def visit(path, depth):
        nonlocal entries, total
        require(depth <= MAX_DEPTH, "artifact tree too deep")
        info = path.lstat()
        key = info.st_dev, info.st_ino
        require(key not in seen, "overlapping artifact trees or aliased entry")
        seen.add(key)
        if stat.S_ISDIR(info.st_mode):
            initial = len(rows)
            # scandir propagates traversal errors. Never compare partial listings.
            with os.scandir(path) as children:
                for child in children:
                    entries += 1
                    require(entries <= MAX_ENTRIES, "too many artifact entries")
                    visit(path / child.name, depth + 1)
            require(len(rows) > initial, "empty artifact directory")
        else:
            require(depth and stat.S_ISREG(info.st_mode) and info.st_nlink == 1,
                    "expected an independent regular artifact")
            mode = stat.S_IMODE(info.st_mode)
            require(mode in (0o644, 0o755), "unsupported artifact mode")
            require(0 < info.st_size <= MAX_FILE_BYTES, "invalid artifact size")
            total += info.st_size
            require(total <= MAX_TREE_BYTES and len(rows) < MAX_FILES, "artifact inventory too large")
            rows.append(dict(path=path.relative_to(root).as_posix(), mode=f"{mode:04o}",
                             size=info.st_size, sha256=_digest(path, info)))
        require(_state(path.lstat()) == _state(info), "artifact entry changed during traversal")

    visit(root, 0)
    return sorted(rows, key=lambda row: row["path"])


def inventory(root):
    return _inventory(root, set())


def compare(compiled, restored):
    seen = set()
    left, right = _inventory(compiled, seen), _inventory(restored, seen)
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
