"""An optional, all-or-nothing input to the four reviewed diagnostic builds.

Only the coordinator calls this after verified archive extraction and version
checks. Cache contents are untrusted bytes. No file in this directory goes
on Lean's import path, supplies instructions, or identifies its own scope.
"""

from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import sys

from tools import native, replay, storage
from tools.repository import require

# These pins form one review unit. The source identity binds all four exact
# module names and bytes (including imports), independently of the live build.
_ARCHIVE = ("4.37.1", "dd354d8f12414de3ca9c53290c70c38f4272bd6d6c9b659da24fd3438873bea1",
            "lean-4.37.1-linux.tar.zst")
_COMPILER = "d42bdbe506509e88ecadfef183c0df6f55ddb4dd0c7a9933cb224000c0688490"
_SOURCES = "555b05bf6b2161982ccad5b8134b1953e0f87f0303670f697dd35d054ef059f9"
# Bundle order and lengths are fixed here. There is no cache-supplied manifest.
_OBJECTS = {
    "SliceBounds": (114800, "497eba88067a70af08b9361db35fd5a21d2d43237d5cfba74205d6134cb813c2"),
    "LengthField": (293560, "0a0905719204494de597b99181cef564331373907d04493b56ffe39ccfa5238f"),
    "FixedBuffer": (407736, "8445916c5d612a08b354b5bd7670623a41056e6e35d3f898e15813e087d3044e"),
    "FifoHistory": (1032568, "874c5c839b04a57b5c0507c6d8c53dab9f93497f3cd34ed8e8989864b2c4b78c"),
}
_FILE = "diagnostic-v2.bin"
_DRIVERS = ("tools/incremental_build.py", "tools/lean_reuse.py", "tools/artifact_equivalence.py")


def environment(work):
    return {"PATH": "/usr/bin:/bin", "LEAN_PATH": str(work), "TMPDIR": str(work),
            "HOME": str(work), "LANG": "C.UTF-8"}


def context(flags):
    """Fixed-size discriminator. The cache supplies no trusted fields or verdicts."""
    root = native.ROOT
    policy = native.model_policy(root, root / "lean")
    checker = native.source_checker(root, policy)
    drivers = replay.identity({name: (root / name).read_bytes() for name in _DRIVERS})
    profile = [_FILE, sys.platform, platform.machine(), native.HOST, _ARCHIVE, _COMPILER,
               _SOURCES, list(_OBJECTS.items()), flags, environment("<private>"), policy, checker, drivers]
    return sha256(json.dumps(profile, sort_keys=True, separators=(",", ":")).encode("ascii")).digest()


def check_materialized(rows):
    """Compare an independent on-disk inventory with the reviewed compiler pins."""
    expected = [dict(path=name + ".olean", size=size, sha256=digest, mode="0644")
                for name, (size, digest) in sorted(_OBJECTS.items())]
    require(rows == expected, "restored artifacts differ from reviewed object pins")


def _profile(compiler, sources, flags):
    require(sys.platform == "linux" and platform.machine() == "x86_64"
            and native.HOST == "x86_64-unknown-linux-gnu" and native.lean_pin() == _ARCHIVE
            and flags == ("-DwarningAsError=true",), "different diagnostic build profile")
    binary = storage.read_regular(compiler, 9040, "Lean compiler")
    require(compiler.stat().st_nlink == 1 and sha256(binary).hexdigest() == _COMPILER,
            "different Lean executable")
    require(type(sources) is dict and sources.keys() == _OBJECTS.keys()
            and all(type(data) is bytes for data in sources.values())
            and replay.identity(sources) == _SOURCES, "different diagnostic sources")


def _candidate(compiler, sources, flags, env):
    runner = Path(env.get("RUNNER_TEMP", ""))
    folder = Path(env.get("LINURA_VERIFY_OBJECTS", ""))
    require(runner.is_absolute() and folder.parent == runner and folder.resolve() == folder
            and not folder.is_relative_to(native.ROOT) and not native.ROOT.is_relative_to(folder)
            and not compiler.is_relative_to(folder) and not folder.is_relative_to(compiler.parent.parent),
            "expected an isolated object directory")
    storage.directory(folder)
    _profile(compiler, sources, flags)
    return folder / _FILE, context(flags)


def _checked(objects):
    require(type(objects) is dict and objects.keys() == _OBJECTS.keys(), "wrong diagnostic object set")
    checked = {}
    for name, (size, digest) in _OBJECTS.items():
        data = objects[name]
        require(type(data) is bytes and len(data) == size and sha256(data).hexdigest() == digest,
                "different diagnostic object")
        checked[name] = data
    return checked


def load(compiler, sources, flags, *, env=os.environ):
    """Return only the immutable bytes read and validated here. A miss builds normally."""
    try:
        path, key = _candidate(compiler, sources, flags, env)
        with os.scandir(path.parent) as entries:
            require(all(entry.name == _FILE for entry in entries), "unexpected object directory entry")
        info = path.lstat()
        size = len(key) + sum(length for length, _ in _OBJECTS.values())
        require(info.st_nlink == 1 and info.st_uid == os.geteuid() and info.st_size == size,
                "unexpected diagnostic bundle")
        data = storage.read_regular(path, size, "diagnostic bundle")
        require(len(data) == size and data.startswith(key), "changed diagnostic bundle or context")
        objects = {}
        start = len(key)
        for name, (length, _) in _OBJECTS.items():
            objects[name] = data[start:start + length]
            start += length
        return _checked(objects)
    except (OSError, ValueError, RuntimeError):
        return None


def save(compiler, sources, flags, objects, *, env=os.environ):
    """Publish a complete verified set once. Never replace or repair existing files."""
    try:
        path, key = _candidate(compiler, sources, flags, env)
        with os.scandir(path.parent) as entries:
            if next(entries, None) is not None:
                return False
        storage.publish(path, key + b"".join(_checked(objects).values()))
        return True
    except (OSError, ValueError, RuntimeError):
        return False


def roundtrip(compiler, sources, flags, objects, work):
    """Exercise the pinned bundle in an empty private directory, even without CI."""
    try:
        _profile(compiler, sources, flags)
    except ValueError:
        # A new profile can still compile locally but has no reviewed bundle.
        return None

    cache = work / "objects"
    cache.mkdir(mode=0o700)
    env = {"RUNNER_TEMP": str(work), "LINURA_VERIFY_OBJECTS": str(cache)}
    require(load(compiler, sources, flags, env=env) is None, "unexpected diagnostic cache hit")
    require(save(compiler, sources, flags, objects, env=env), "diagnostic bundle did not stage")
    restored = load(compiler, sources, flags, env=env)
    require(restored == objects, "diagnostic bundle did not round-trip")

    changed = dict(sources, SliceBounds=sources["SliceBounds"] + b" -- changed")
    require(load(compiler, changed, flags, env=env) is None, "changed diagnostic source reused")
    require(load(compiler, sources, (), env=env) is None, "changed diagnostic flags reused")
    # Change one byte without changing the file size. Never touch the runner's candidate.
    path = cache / _FILE
    key = context(flags)
    data = storage.read_regular(path, len(key) + sum(map(len, objects.values())), "round-trip bundle")
    require(data == key + b"".join(objects[name] for name in _OBJECTS), "changed staged bundle")
    path.write_bytes(data[:-1] + bytes([data[-1] ^ 1]))
    require(load(compiler, sources, flags, env=env) is None, "corrupt diagnostic bundle reused")
    return restored
