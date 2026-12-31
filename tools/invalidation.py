"""Repository-wide compile-only invalidation experiment. Never skips mandatory CI."""

from hashlib import sha256
import io
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic_ns

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools import incremental, native, replay, storage  # noqa: E402
from tools.evidence import canonical  # noqa: E402
from tools.repository import ROOT, parse_json, require  # noqa: E402

FORMAT = "linura-verify.invalidation/v1"
LIMIT = 16 << 20
WORKER = ROOT / "tools/compile_inventory.py"
FLAGS = ("-I", "-B", "-S")
ENV = dict(PATH=os.defpath, LC_ALL="C", GIT_NO_REPLACE_OBJECTS="1", GIT_NO_LAZY_FETCH="1",
           GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="",
           GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0")
GLOBAL = {*native.CONSUMER_INPUTS, "tools/invalidation.py", "tools/compile_inventory.py",
          "tools/incremental.py", "tools/native.py", "tools/repository.py"}


def inventory(root, revision):
    """Read immutable blobs, never a worktree, checkout filter or candidate program."""
    require(re.fullmatch("[0-9a-f]{40}", revision), "expected full commit ID")
    git = ["git", "-c", "core.hooksPath=" + os.devnull]
    def read(*args):
        return native.run_tool([*git, *args], env=ENV, cwd=root, limit=1 << 20, timeout=15, capture_errors=True)
    require(read("cat-file", "-t", revision) == b"commit\n", "expected commit")
    raw = read("ls-tree", "-rlz", revision)
    paths = raw.split(b"\0")
    require(paths.pop() == b"" and 0 < len(paths) <= 2048, "unsupported repository size")
    expected = {}
    total = 0
    for entry in paths:
        line, path = entry.decode("ascii").split("\t", 1)
        mode, kind, oid, size = line.split()
        require(mode in ("100644", "100755") and kind == "blob" and re.fullmatch("[a-f0-9]{40}", oid)
                and re.fullmatch(r"[a-zA-Z0-9._/-]{1,256}", path) and path not in expected, "unsupported tree")
        total += int(size)
        require(0 <= int(size) <= 1 << 20 and total <= LIMIT, "repository byte limit")
        expected[path] = mode, oid, int(size)
    # The validated object sizes fix the exact maximum response from local Git.
    data = subprocess.run([*git, "cat-file", "--batch"], cwd=root, env=ENV, timeout=20, check=True,
                          input=b"".join(oid.encode() + b"\n" for _, oid, _ in expected.values()),
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL).stdout
    stream = io.BytesIO(data)
    files = {}
    for path, (mode, oid, size) in expected.items():
        require(stream.readline(100) == f"{oid} blob {size}\n".encode(), "unexpected Git object")
        content = stream.read(size)
        require(len(content) == size and stream.read(1) == b"\n", "truncated Git object")
        files[path] = (mode, content)
    require(not stream.read(1), "trailing Git output")
    return files


def runtime():
    files = {path: (ROOT / path).read_bytes() for path in GLOBAL if path.endswith(".py")}
    files["compiler"] = Path(sys.executable).read_bytes()
    return replay.identity(dict(files, configuration=canonical(
        [FORMAT, FLAGS, sys.version, sys.implementation.cache_tag, sys.platform, platform.machine(),
         native.HOST, sys.byteorder, "exec", 0, "marshal-v2"])))


def process(sources, selected, context):
    with TemporaryDirectory() as tmp:
        request = canonical(dict(sources=sources, selected=selected, context=context))
        require(len(request) <= 64 << 20, "oversized compiler request")
        (Path(tmp) / "inputs.json").write_bytes(request)
        raw = native.run_tool([sys.executable, *FLAGS, str(WORKER)], cwd=tmp, env={"PATH": os.defpath},
                              limit=32 << 20, timeout=25, capture_errors=True)
    result = parse_json(raw.decode("ascii"), "compiler inventory", integer_only=True)
    require(type(result) is dict and set(result) == {"imports", "rows"} and type(result["imports"]) is dict
            and result["imports"].keys() == sources.keys() and type(result["rows"]) is dict
            and set(result["rows"]) == set(selected), "incomplete compiler output")
    return result


def compare(trial, files, runtime_id):
    inputs = {path: mode.encode() + b"\0" + data for path, (mode, data) in files.items()}
    sources = {path: data.decode("utf-8") for path, (_, data) in files.items() if path.endswith(".py")}
    require(sources, "missing Python inventory")
    fixed = {path: data for path, data in inputs.items() if path not in sources or path in GLOBAL}
    context = replay.identity(dict(fixed, **{"@runtime": runtime_id.encode()}))
    links = process(sources, [], context)["imports"]
    fallback = any(links[k] is None or not re.fullmatch(r"(?:tests|tools|examples)/[A-Za-z_]\w*\.py", k)
                   or k.endswith("/__init__.py") for k in sources)
    if not fallback:
        try:
            graph, groups = incremental.batches(
                {k: context.encode() + inputs[k] for k in sources},
                {k: tuple(parents) for k, parents in links.items()})
        except ValueError:
            fallback = True
    if fallback:
        # Unknown imports or a selector limit cannot justify selective reuse.
        trial.index = None
        graph = {"all": incremental.Fact(canonical([context, replay.identity(inputs)]))}
        groups = {"all": sorted(sources)}

    calls = []

    def evaluate(selected, prior):
        names = sorted(name for key in selected for name in groups[key])
        start = monotonic_ns()
        fresh = process(sources, names, context)
        require(fresh["imports"] == links, "dependency inventory changed")
        for key in selected:
            prior[key] = canonical({name: fresh["rows"][name] for name in groups[key]})
        calls.append(dict(compiled=names, elapsed_ns=monotonic_ns() - start))
        return prior, replay.identity(prior).encode()

    result = trial.compare(graph, frozenset(graph), evaluate, changing_roots=True)
    if fallback:
        trial.index = None
    require(len(calls) == 2 and calls[1]["compiled"] == sorted(sources), "missing clean comparison")
    return dict(inventory=replay.identity(inputs), context=context, sources=len(sources), imports=links,
                fallback=fallback, observation=result["observation"], incremental=calls[0], clean=calls[1],
                reused=sorted(name for key in result["reused"] for name in groups[key]))


def experiment(root, base, target, state):
    import fcntl

    state = storage.directory(state, create=True)
    marker = state / "quarantine"
    trial = incremental.Trial()
    with (state / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        require(not marker.exists() and not marker.is_symlink(), "invalidator quarantined")
        host = runtime()
        report = dict(format=FORMAT, diagnostic_only=True, full_verification_required=True,
                      base=base, target=target, runtime=host)
        try:
            before = inventory(root, base)
            previous = compare(trial, before, host)
            after = inventory(root, target)
            current = compare(trial, after, host)
            require(runtime() == host, "compiler or checker changed")
        except ValueError:
            if trial.disabled:
                marker.mkdir()
                storage.sync_directory(state)
                (left, _), (right, _) = trial.disagreement
                affected = {k: [sha256(left[k]).hexdigest(), sha256(right[k]).hexdigest()]
                            for k in left if left[k] != right[k]}
                storage.publish(marker / "incident.json", canonical(dict(report, differences=affected)))
            raise
        report.update(previous=previous["inventory"], added=sorted(after.keys() - before.keys()),
                      deleted=sorted(before.keys() - after.keys()),
                      changed=sorted(k for k in before.keys() & after.keys() if before[k] != after[k]))
        return dict(report, **current)


def main(argv):
    try:
        require(len(argv) == 3, "usage: invalidation.py BASE TARGET STATE")
        result = experiment(ROOT, *argv[:2], Path(argv[2]))
    except (ValueError, OSError, subprocess.SubprocessError, RuntimeError):
        print("Incremental comparison unavailable or quarantined. Run full verification.", file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
