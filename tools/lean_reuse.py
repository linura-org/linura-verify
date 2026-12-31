"""Private, one-run compilation of reviewed diagnostic dependencies.

The coordinator either compiles or verifies every byte against the reviewed
object pins. Forked workers inherit immutable bytes. No worker directory,
proof, test driver or cached verdict feeds the build.
"""

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from tools import incremental_build, native, replay, storage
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
    "fifo-history": ("FifoHistory",), "fifo-progress": ("FifoHistory",),
    "observed-queue": ("FifoHistory",), "fifo-cancellation": ("FifoHistory",),
}
_FLAGS = ("-DwarningAsError=true",)
_LIMIT = 8 * 1024 * 1024
_active = ContextVar("diagnostic_lean_objects", default=None)


def _environment(work):
    return {"PATH": "/usr/bin:/bin", "LEAN_PATH": str(work), "TMPDIR": str(work),
            "HOME": str(work), "LANG": "C.UTF-8"}


def _read(path):
    data = storage.read_regular(path, _LIMIT, "Lean build input or output")
    require(0 < len(data) <= _LIMIT and path.stat().st_nlink == 1, "invalid Lean build file")
    return data


def _tool(compiler):
    return native.HOST, native.lean_pin(), compiler, sha256(_read(compiler)).digest(), _FLAGS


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
        print("Restored four pinned diagnostic modules", flush=True)
        return _Snapshot(out, source, tool, tuple(objects.items()), replay.identity(objects), "restored")

    objects = {}
    with TemporaryDirectory(dir=out) as folder:
        work = Path(folder)
        expected = {}
        for name, data in sources.items():
            src, obj = f"{name}.lean", f"{name}.olean"
            expected[src] = data
            (work / src).write_bytes(data)
            native.run_tool([compiler, *_FLAGS, "-o", obj, src], cwd=work, env=_environment(work))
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
    if incremental_build.save(compiler, sources, _FLAGS, objects):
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
    require(tuple(flags) == (compiler, *_FLAGS) and env == _environment(work)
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
