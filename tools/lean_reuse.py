"""Private, one-run compilation of reviewed diagnostic dependencies.

The coordinator either compiles or verifies every byte against the reviewed
object pins. Forked workers inherit immutable bytes. No worker directory,
proof, test driver or cached verdict feeds the build.
"""

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, replace
from hashlib import sha256
from pathlib import Path
import stat
from tempfile import TemporaryDirectory

from tools import artifact_equivalence, incremental_build, native, replay, storage
from tools.repository import require

# Pin complete source bytes, including imports and elaborator commands. A
# changed module takes the ordinary build path until its closure is reviewed.
_SOURCES = {
    "SliceBounds": "d458efee6f70e67f5fabf57db352437df1b590ab0006ac4886665a4274d940a6",
    "LengthField": "382f231259a654f4d1e7df61db588d68f4ec66294ed3c1f2f1cfed1bd7d862e6",
    "FixedBuffer": "1d6a63e9b6e64f7209a9114ba9b4a9172eee318603df3e2ecf98e47962b9c74c",
    "FifoHistory": "d7971a51c1fbe20d89d3e08a775dcc14613bff22d7ef4cc5478a5c59934a0fd8",
}
# Each prefix includes every local import in build order. The only other
# imports (Init and Lean) come from the same pinned compiler distribution.
_BUFFER = ("SliceBounds", "LengthField", "FixedBuffer")
_PREFIXES = {
    "buffer": _BUFFER, "ownership": _BUFFER, "parser": _BUFFER[:2],
    "sequences": _BUFFER[:2], "borrow": _BUFFER[:1],
    "cleanup": _BUFFER, "buffer-abi": _BUFFER, "sequence-frames": _BUFFER[:2],
    "lifetime": _BUFFER[:1], "mutable-views": _BUFFER[:1], "subloans": _BUFFER[:1],
    "queue-publication": ("FifoHistory",),
    "fifo-history": ("FifoHistory",), "fifo-progress": ("FifoHistory",),
    "observed-queue": ("FifoHistory",), "fifo-cancellation": ("FifoHistory",),
}
_FLAGS = ("-DwarningAsError=true",)
_LIMIT = 8 * 1024 * 1024
_active = ContextVar("diagnostic_lean_objects", default=None)


def _read(path):
    data = storage.read_regular(path, _LIMIT, "Lean build input or output")
    require(0 < len(data) <= _LIMIT and path.stat().st_nlink == 1, "invalid Lean build file")
    return data


def _tool(compiler):
    return (native.HOST, native.lean_pin(), compiler, sha256(_read(compiler)).digest(),
            _FLAGS, incremental_build.context(_FLAGS))


@dataclass(frozen=True)
class _Snapshot:
    out: Path
    source: Path
    tool: tuple
    objects: tuple
    digest: str
    origin: str = "compiled"


def prepare(compiler, root, out):
    """Call only in the full build after archive and version verification."""
    storage.directory(out)
    source = root / "lean"
    tool = _tool(compiler)
    sources = {name: _read(source / f"{name}.lean") for name in _SOURCES}
    if any(sha256(data).hexdigest() != _SOURCES[name] for name, data in sources.items()):
        return None

    objects = incremental_build.load(compiler, sources, _FLAGS)
    if objects is not None:
        require(_tool(compiler) == tool, "changed Lean compiler")
        snapshot = _Snapshot(out, source, tool, tuple(objects.items()), replay.identity(objects), "restored")
        with TemporaryDirectory(dir=out) as folder:
            _compare(compiler, replace(snapshot, out=Path(folder)), warm=True)
        require(_tool(compiler) == tool, "changed Lean compiler or build context")
        print("Restored four pinned diagnostic modules", flush=True)
        return snapshot

    objects = {}
    with TemporaryDirectory(dir=out) as folder:
        work = Path(folder)
        expected = {}
        for name, data in sources.items():
            src, obj = f"{name}.lean", f"{name}.olean"
            expected[src] = data
            (work / src).write_bytes(data)
            native.run_tool([compiler, *_FLAGS, "-o", obj, src], cwd=work, env=incremental_build.environment(work))
            require({p.name for p in work.iterdir()} == set(expected) | {obj},
                    "unexpected Lean compilation outputs")
            binary = _read(work / obj)
            require(binary.startswith(b"olean") and bytes(work) not in binary,
                    "invalid or directory-dependent Lean object")
            expected[obj] = binary
            require(all(_read(work / path) == content for path, content in expected.items()),
                    "changed Lean compilation prefix")
            objects[name] = binary
        require(_tool(compiler) == tool, "changed Lean compiler")
        restored = incremental_build.roundtrip(compiler, sources, _FLAGS, objects, work)
        if restored is not None:
            snapshot = _Snapshot(work, source, tool, tuple(restored.items()), replay.identity(restored), "restored")
            _compare(compiler, snapshot)
        else:
            print("No reviewed bundle for this diagnostic build profile", flush=True)
    require(_tool(compiler) == tool, "changed Lean compiler")
    if restored is not None and incremental_build.save(compiler, sources, _FLAGS, objects):
        print("Staged four freshly verified diagnostic modules", flush=True)
    require(_tool(compiler) == tool, "changed Lean compiler")
    return _Snapshot(out, source, tool, tuple(objects.items()), replay.identity(objects))


@contextmanager
def activate(snapshot):
    """Limit reuse to the coordinator's selected diagnostic jobs."""
    token = _active.set(snapshot)
    try:
        yield
    finally:
        _active.reset(token)


def restore(compiler, source, work, flags, module, *, env):
    """After ordinary source staging, copy one matching object or compile normally."""
    snapshot = _active.get()
    if snapshot is None:
        return False
    prefix = _PREFIXES.get(work.name, ())
    if module not in prefix:
        return False
    require(work.parent == snapshot.out and work.resolve() == work and source == snapshot.source,
            "wrong Lean diagnostic workspace")
    require(tuple(flags) == (compiler, *_FLAGS) and env == incremental_build.environment(work)
            and _tool(compiler) == snapshot.tool, "changed Lean diagnostic context")

    chain = prefix[:prefix.index(module) + 1]
    expected = {f"{m}.lean" for m in chain} | {f"{m}.olean" for m in chain[:-1]}
    for path in work.iterdir():
        require(path.is_file() and not path.is_symlink(), "invalid Lean workspace entry")
        if path.suffix in (".lean", ".ilean", ".so") or ".olean" in path.name:
            require(path.name in expected, "unexpected file in Lean diagnostic workspace")
    objects = dict(snapshot.objects)
    require(objects.keys() == _SOURCES.keys() and replay.identity(objects) == snapshot.digest,
            "changed Lean diagnostic objects")
    for name in chain:
        filename = f"{name}.lean"
        data = _read(source / filename)
        require(sha256(data).hexdigest() == _SOURCES[name] and _read(work / filename) == data,
                "changed Lean diagnostic source")
        binary = objects[name]
        output = work / f"{name}.olean"
        if name == module:
            with output.open("xb") as stream:
                stream.write(binary)
        require(_read(output) == binary, "changed Lean diagnostic output")
    return True


def _compare(compiler, snapshot, *, warm=False):
    """Inspect actual restore outputs against fresh files or independent object pins."""
    compiled = snapshot.out / "compiled"
    restored = snapshot.out / "restored"
    if warm:
        # The bundle carries no filesystem modes. Derive the expected mode
        # of a regular new file under this process's umask outside the cache.
        probe = snapshot.out / "mode"
        probe.touch(exist_ok=False)
    else:
        compiled.mkdir(mode=0o700)
    restored.mkdir(mode=0o700)
    flags = (compiler, *_FLAGS)
    with activate(snapshot):
        for job in ("buffer", "fifo-history"):
            work = snapshot.out / job
            work.mkdir(mode=0o700)
            stage = native.lean_tools(compiler, snapshot.source, work)[0]
            for name in _PREFIXES[job]:
                stage(name)
                require(restore(compiler, snapshot.source, work, flags, name, env=incremental_build.environment(work)),
                        "diagnostic restore unexpectedly declined")
            expected = {name + suffix for name in _PREFIXES[job] for suffix in (".lean", ".olean")}
            require({p.name for p in work.iterdir()} == expected, "unexpected diagnostic restore outputs")
            for name in _PREFIXES[job]:
                filename = f"{name}.olean"
                fresh, copy = snapshot.out / filename, work / filename
                before, after = (probe if warm else fresh).lstat(), copy.lstat()
                require(stat.S_ISREG(before.st_mode) and before.st_mode == after.st_mode
                        and before.st_nlink == after.st_nlink == 1, "different diagnostic object modes or links")
                # The bundle carries bytes only. Normalize the comparison views
                # inside the private scratch directory after comparing actual modes.
                copy.rename(restored / filename).chmod(0o644)
                if not warm:
                    fresh.rename(compiled / filename).chmod(0o644)
    if warm:
        incremental_build.check_materialized(artifact_equivalence.inventory(restored))
        print("Checked warm materialization against reviewed object pins", flush=True)
        return
    result = artifact_equivalence.compare(compiled, restored)
    require(result["equivalent"] and result["file_count"] == len(_SOURCES)
            and result["total_bytes"] == sum(len(data) for _, data in snapshot.objects),
            "incomplete diagnostic artifact comparison")
    print(f"Checked diagnostic restore against clean compilation {result['inventory_sha256']}", flush=True)
