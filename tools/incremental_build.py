"""An optional, all-or-nothing input to the four reviewed diagnostic builds.

Only the coordinator calls this after verified archive extraction and version
checks. Cache contents are untrusted bytes. No file in this directory goes
on Lean's import path, supplies instructions, or identifies its own scope.
"""

from hashlib import sha256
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
_FILE = "diagnostic-v1.bin"


def _candidate(compiler, sources, flags):
    runner = Path(os.environ.get("RUNNER_TEMP", ""))
    folder = Path(os.environ.get("LINURA_VERIFY_OBJECTS", ""))
    require(runner.is_absolute() and folder.parent == runner and folder.resolve() == folder
            and not folder.is_relative_to(native.ROOT) and not native.ROOT.is_relative_to(folder)
            and not compiler.is_relative_to(folder) and not folder.is_relative_to(compiler.parent.parent),
            "expected an isolated object directory")
    storage.directory(folder)
    require(sys.platform == "linux" and platform.machine() == "x86_64"
            and native.HOST == "x86_64-unknown-linux-gnu" and native.lean_pin() == _ARCHIVE
            and flags == ("-DwarningAsError=true",), "different diagnostic build profile")
    binary = storage.read_regular(compiler, 9040, "Lean compiler")
    require(compiler.stat().st_nlink == 1 and sha256(binary).hexdigest() == _COMPILER,
            "different Lean executable")
    require(type(sources) is dict and sources.keys() == _OBJECTS.keys()
            and all(type(data) is bytes for data in sources.values())
            and replay.identity(sources) == _SOURCES, "different diagnostic sources")
    return folder / _FILE


def _checked(objects):
    require(type(objects) is dict and objects.keys() == _OBJECTS.keys(), "wrong diagnostic object set")
    checked = {}
    for name, (size, digest) in _OBJECTS.items():
        data = objects[name]
        require(type(data) is bytes and len(data) == size and sha256(data).hexdigest() == digest,
                "different diagnostic object")
        checked[name] = data
    return checked


def load(compiler, sources, flags):
    """Return only the immutable bytes read and validated here. A miss builds normally."""
    try:
        path = _candidate(compiler, sources, flags)
        with os.scandir(path.parent) as entries:
            require(all(entry.name == _FILE for entry in entries), "unexpected object directory entry")
        info = path.lstat()
        size = sum(length for length, _ in _OBJECTS.values())
        require(info.st_nlink == 1 and info.st_uid == os.geteuid() and info.st_size == size,
                "unexpected diagnostic bundle")
        data = storage.read_regular(path, size, "diagnostic bundle")
        require(len(data) == size, "changed diagnostic bundle")
        objects = {}
        start = 0
        for name, (length, _) in _OBJECTS.items():
            objects[name] = data[start:start + length]
            start += length
        return _checked(objects)
    except (OSError, ValueError, RuntimeError):
        return None


def save(compiler, sources, flags, objects):
    """Publish a complete verified set once. Never replace or repair existing files."""
    try:
        path = _candidate(compiler, sources, flags)
        with os.scandir(path.parent) as entries:
            if next(entries, None) is not None:
                return False
        storage.publish(path, b"".join(_checked(objects).values()))
        return True
    except (OSError, ValueError, RuntimeError):
        return False
