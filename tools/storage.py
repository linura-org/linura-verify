"""Local, single-owner storage. Files are evidence candidates, never authority."""

from hashlib import sha256
import os
from pathlib import Path
import re
import stat
from tempfile import NamedTemporaryFile

from tools.repository import require


def sync_directory(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def directory(path, *, create=False):
    """Use an existing trusted parent. Never follow an alias to create a store."""
    path = Path(path).absolute()
    require(path.name != ".." and path.parent.is_dir() and path.parent.resolve() == path.parent
            and not path.is_symlink(), "missing or redirected store parent")
    if create:
        path.mkdir(mode=0o700, exist_ok=True)
    info = path.lstat()
    require(stat.S_ISDIR(info.st_mode) and info.st_uid == os.geteuid() and not info.st_mode & 0o077,
            "expected a private directory owned by the consumer")
    if create:
        sync_directory(path.parent)
    return path


def read_regular(path, limit, label):
    """Read at most one byte over the limit. Reject redirects and special files."""
    if not path.is_file() or path.resolve() != path:
        raise ValueError(f"Expected a regular {label}")

    def open_regular(name, flags):
        return os.open(name, flags | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))

    with open(path, "rb", opener=open_regular) as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError(f"Expected a regular {label}")
        return stream.read(limit + 1)


def publish(path, data, *, replace=False):
    """Sync complete bytes before making the final name visible in the same directory."""
    stream = NamedTemporaryFile(dir=path.parent, prefix=".pending-", delete=False)
    staged = Path(stream.name)
    try:
        with stream:
            if stream.write(data) != len(data):
                raise OSError("short evidence write")
            stream.flush()
            os.fsync(stream.fileno())
        if replace:
            staged.replace(path)
        else:
            try:
                os.link(staged, path)
            except FileExistsError:
                require(read_regular(path, len(data), "stored object") == data, "conflicting stored object")
        if os.name == "posix":
            sync_directory(path.parent)
    finally:
        staged.unlink(missing_ok=True)


def manifest_name(data):
    return f"replay-{sha256(data).hexdigest()}.json"


def commit(root, packet, manifest):
    """Publish the replay last. An orphan packet cannot describe a completed run."""
    root = directory(root, create=True)
    publish(root / f"proof-{sha256(packet).hexdigest()}.json", packet)
    publish(root / manifest_name(manifest), manifest)


def reserve(root, job):
    """The deterministic producer has one attempt per named job, even after a crash."""
    require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", job), "invalid proof job")
    root = directory(root, create=True)
    try:
        with (root / job).open("xb") as marker:
            os.fsync(marker.fileno())
    except FileExistsError as exc:
        raise ValueError("proof job already attempted") from exc
    sync_directory(root)
