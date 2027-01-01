"""Materialize or recheck a pinned FIFO forecast. Never execute the predicted sources."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
import stat
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import predict_integration as forecast, storage  # noqa: E402

FORMAT = "linura-verify.predict-build/v1"
MAX_ENTRIES = 2048
MAX_FILE = 1024 * 1024
MAX_BYTES = 32 * MAX_FILE
MODES = {b"100644": 0o644, b"100755": 0o755}


def inventory(repo, tree):
    """Bound each directory before listing it, and each blob before reading it."""
    pending = [(Path(), tree)]
    entries = {}
    total = 0
    while pending:
        parent, oid = pending.pop()
        if int(forecast.text(repo, "cat-file", "-s", oid)) > MAX_FILE:
            raise forecast.Blocked("tree_limit")
        listing = forecast.git(repo, "ls-tree", "-lz", oid)[1]
        if not listing.endswith(b"\0"):
            raise forecast.Blocked("empty_or_invalid_directory")
        for entry in listing[:-1].split(b"\0"):
            fields, raw = entry.split(b"\t", 1)
            mode, kind, child, size = fields.split()
            if (not re.fullmatch(rb"[A-Za-z0-9._-]{1,128}", raw)
                    or raw.lower() in (b".", b"..", b".git")):
                raise forecast.Blocked("unsafe_path")
            path = parent / raw.decode("ascii")
            if path in entries or len(entries) >= MAX_ENTRIES or len(path.parts) > 16:
                raise forecast.Blocked("tree_limit")
            child = child.decode("ascii")
            if (mode, kind) == (b"040000", b"tree"):
                pending.append((path, child))
                entries[path] = None
            elif mode in MODES and kind == b"blob":
                length = int(size)
                total += length
                if not 0 <= length <= MAX_FILE or total > MAX_BYTES:
                    raise forecast.Blocked("blob_limit")
                entries[path] = (MODES[mode], child, length)
            else:
                raise forecast.Blocked("unsupported_entry")
    return entries, total


def transfer(repo, root, entries, verify):
    # Directory entries precede their children. Never descend into an unexpected
    # directory or follow a replaced path. The offline runner must have stopped.
    if verify:
        if root.resolve() != root or not root.is_dir():
            raise forecast.Blocked("invalid_output")
        seen = set()
        for directory in [root, *(root / p for p, item in entries.items() if item is None)]:
            if not stat.S_ISDIR(directory.lstat().st_mode):
                raise forecast.Blocked("changed_directory")
            for child in directory.iterdir():
                name = child.relative_to(root)
                if name not in entries:
                    raise forecast.Blocked("extra_entry")
                seen.add(name)
        if seen != entries.keys():
            raise forecast.Blocked("missing_entry")

    for path, item in entries.items():
        dest = root / path
        if item is None:
            if not verify:
                dest.mkdir()
            continue
        mode, oid, length = item
        blob = forecast.git(repo, "cat-file", "blob", oid)[1]
        if len(blob) != length:
            raise forecast.Blocked("blob_changed")
        if verify:
            info = dest.lstat()
            if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                    or stat.S_IMODE(info.st_mode) != mode or info.st_size != length
                    or storage.read_regular(dest, length, "predicted source") != blob):
                raise forecast.Blocked("changed_file")
        else:
            with dest.open("xb") as stream:
                stream.write(blob)
            dest.chmod(mode)


def snapshot(repo, base, candidates, out, *, verify=None):
    if not 1 <= len(candidates) <= 3:
        raise forecast.Blocked("queue_size")
    repo, out = repo.resolve(strict=True), out.absolute()
    if out.resolve() != out or out.is_relative_to(repo) or not out.parent.is_dir():
        raise forecast.Blocked("invalid_output")
    queue = forecast.plan(base, candidates, ())
    pins = [queue["base"], *queue["candidates"]]
    forecast.check_pins(repo, pins)
    runtime = forecast.runtime()
    created = False
    try:
        with TemporaryDirectory(prefix="verify-build-") as directory:
            scratch = Path(directory)
            forecast.objects(repo, scratch, pins)
            steps = []
            forecast.integrate(scratch, queue, steps, check=False)
            tree = steps[-1]["tree"]
            report = dict(format=FORMAT, advisory_only=True, queue=queue, steps=steps, tree=tree, runtime=runtime)
            # Retain this identifier with the caller, outside the tested directory.
            digest = sha256(json.dumps(report, sort_keys=True).encode("ascii")).hexdigest()
            if verify is not None and verify != digest:
                raise forecast.Blocked("prediction_changed")
            entries, total = inventory(scratch, tree)
            if verify is None:
                out.mkdir(mode=0o700, exist_ok=False)
                created = True
            transfer(scratch, out, entries, verify is not None)
        forecast.check_pins(repo, pins)
        forecast.check_runtime(runtime)
    except BaseException:
        if created:
            shutil.rmtree(out)
        raise
    return dict(report, prediction=digest, status="materialized" if created else "unchanged",
                files=sum(item is not None for item in entries.values()), bytes=total)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--base", nargs=2, metavar=("REF", "COMMIT"), required=True)
    parser.add_argument("--candidate", nargs=3, metavar=("PR", "REF", "COMMIT"), required=True, action="append")
    parser.add_argument("--out", type=Path, required=True, help="fresh directory outside the source repository")
    parser.add_argument("--verify", metavar="PREDICTION", help="recheck existing output against the original digest")
    args = parser.parse_args()
    try:
        result = snapshot(args.repo, args.base, args.candidate, args.out, verify=args.verify)
    except forecast.Blocked as error:
        failure = error.details
    except (OSError, ValueError, RuntimeError):
        failure = dict(reason="invalid_git_data_or_storage")
    else:
        print(json.dumps(result, sort_keys=True))
        return 0
    print(json.dumps(dict(format=FORMAT, advisory_only=True, status="blocked", failure=failure), sort_keys=True))
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
