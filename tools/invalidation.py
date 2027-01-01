"""Repository-wide compile-only invalidation experiment. Never skips mandatory CI."""

from base64 import b64decode
from hashlib import sha256
import io
import json
import marshal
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

from tools import import_components, incremental, native, replay, storage  # noqa: E402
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
          "tools/incremental.py", "tools/import_components.py", "tools/native.py", "tools/repository.py"}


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
    # Include the observed Python build configuration, including shared builds.
    import sysconfig
    config = sysconfig.get_config_vars()
    library = Path(config.get("LIBDIR") or "") / (config.get("LDLIBRARY") or "")
    if library.is_absolute() and library.is_file():
        files["compiler-library"] = library.read_bytes()
    return replay.identity(dict(files, configuration=canonical(
        [FORMAT, FLAGS, sys.version, sys.implementation.cache_tag, sys.platform, platform.machine(),
         native.HOST, sys.byteorder, config.get("CFLAGS"), config.get("SOABI"), "exec", 0, marshal.version])))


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
    for edges in result["imports"].values():
        require(edges is None or (type(edges) is list and all(type(k) is str and k in sources for k in edges)),
                "invalid import inventory")
    for row in result["rows"].values():
        require(type(row) is list and len(row) == 2 and type(row[0]) is str and re.fullmatch("[0-9a-f]{64}", row[0])
                and type(row[1]) is str and b64decode(row[1], validate=True), "invalid compiler artifact")
    return result


def compare(trial, files, runtime_id):
    # Withhold the index even while preparing the graph. An interrupted scan
    # must force a complete retry just like an interrupted compiler.
    index, trial.index = trial.index, None
    inputs = {path: mode.encode() + b"\0" + data for path, (mode, data) in files.items()}
    sources = {path: (mode, data.decode("utf-8")) for path, (mode, data) in files.items() if path.endswith(".py")}
    require(sources, "missing Python inventory")
    fixed = {path: data for path, data in inputs.items() if path not in sources or path in GLOBAL}
    context = replay.identity({**fixed, "@runtime": runtime_id.encode()})
    links = process(sources, [], context)["imports"]
    reason = None
    if any(links[k] is None for k in sources):
        reason = "unresolved-import"
    elif any(not re.fullmatch(r"(?:tests|tools|examples)/[A-Za-z_]\w*\.py", k)
             or k.endswith("/__init__.py") for k in sources):
        reason = "unsupported-layout"
    else:
        try:
            graph, groups = import_components.batches(
                {k: context.encode() + inputs[k] for k in sources},
                {k: tuple(parents) for k, parents in links.items()})
        except import_components.Limit as limit:
            reason = str(limit)
        except ValueError:
            reason = "selector-rejected"
    fallback = reason is not None
    if fallback:
        # Unknown imports or a selector limit cannot justify selective reuse.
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

    if not fallback:
        trial.index = index
    result = trial.compare(graph, frozenset(graph), evaluate, changing_roots=True)
    if fallback:
        trial.index = None
    require(len(calls) == 2 and calls[1]["compiled"] == sorted(sources), "missing clean comparison")
    return dict(inventory=replay.identity(inputs), context=context, sources=len(sources), imports=links,
                fallback=fallback, fallback_reason=reason, components=None if fallback else len(graph),
                largest_component=None if fallback else max(map(len, groups.values())),
                observation=result["observation"], incremental=calls[0], clean=calls[1],
                reused=sorted(name for key in result["reused"] for name in groups[key]))


def experiment(root, base, target, state):
    import fcntl

    state = storage.directory(state, create=True)
    marker = state / "quarantine"
    trial = incremental.Trial()
    lock = os.open(state, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW)
    try:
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
                marker.mkdir(mode=0o700)
                storage.sync_directory(state)
                (left, _), (right, _) = trial.disagreement
                affected = {}
                for key in left:
                    if left[key] != right[key]:
                        a, b = json.loads(left[key]), json.loads(right[key])
                        for name in a:
                            if a[name] != b[name]:
                                affected[name] = dict(selector=key, binding_changed=a[name][0] != b[name][0],
                                                      artifact_changed=a[name][1] != b[name][1],
                                                      observations=[sha256(canonical(row[name])).hexdigest()
                                                                    for row in (a, b)])
                storage.publish(marker / "incident.json", canonical(dict(report, differences=affected)))
            raise
        report.update(previous=previous["inventory"], added=sorted(after.keys() - before.keys()),
                      deleted=sorted(before.keys() - after.keys()),
                      changed=sorted(k for k in before.keys() & after.keys() if before[k] != after[k]))
        return dict(report, **current)
    finally:
        os.close(lock)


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
