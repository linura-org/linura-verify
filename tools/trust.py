"""Local consumer policy. The protected directory is independent of evidence backups."""

from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import time

from tools import evidence, repository, storage
from tools.evidence import canonical
from tools.repository import require

FORMAT = "linura-verify.policy/v1"
RECEIPT = "linura-verify.receipt/v2"
MAX_POLICY = 16384
MAX_EPOCH = 2**63 - 1
DIGEST = r"[0-9a-f]{64}"


class Denied(ValueError):
    """A definite policy or integrity failure."""


class Unavailable(Exception):
    """An unavailable, stale or changing trust snapshot."""


def digest(data):
    return sha256(data).hexdigest()


def read_record(path, limit, label, *, digits=None):
    data = storage.read_regular(Path(path).absolute(), limit, label)
    require(0 < len(data) <= limit and data.endswith(b"\n"), f"missing or oversized {label}")
    repository.scan_json(data[:-1], max_depth=16, max_string=1024, ascii_only=True, max_digits=digits)
    value = json.loads(data, object_pairs_hook=repository.unique_object,
                       parse_int=evidence.integer if digits is None else int,
                       parse_float=evidence.reject_number, parse_constant=evidence.reject_number)
    require(type(value) is dict and canonical(value) == data, f"noncanonical {label}")
    return value


def identity(value):
    return type(value) is str and re.fullmatch(DIGEST, value) is not None


def read_policy(path):
    policy = read_record(path, MAX_POLICY, "policy", digits=19)
    require(set(policy) == {"format", "epoch", "valid_from", "expires", "checker", "plan", "revoked"}
            and policy["format"] == FORMAT, "unknown trust policy")
    for key in ("epoch", "valid_from", "expires"):
        require(type(policy[key]) is int and 0 <= policy[key] <= MAX_EPOCH, "bad policy counter")
    require(policy["epoch"] > 0 and policy["valid_from"] < policy["expires"]
            and identity(policy["checker"]) and identity(policy["plan"]), "invalid policy scope")
    revoked = policy["revoked"]
    require(type(revoked) is list and len(revoked) <= 128 and all(map(identity, revoked))
            and revoked == sorted(set(revoked)), "invalid revocations")
    return policy


def eligible(policy, packet=None):
    if set(policy["revoked"]).intersection((policy["checker"], policy["plan"], packet)):
        raise Denied("REVOKED")
    check_time(policy)


def check_time(policy):
    if not policy["valid_from"] <= int(time.time()) < policy["expires"]:
        raise Unavailable("TRUST_EXPIRED_OR_NOT_YET_VALID")


@contextmanager
def locked(directory, *, write=False):
    """Serialize policy replacement with the short final evaluation, never with Lean."""
    import fcntl

    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        try:
            fcntl.flock(fd, (fcntl.LOCK_EX if write else fcntl.LOCK_SH) | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise Unavailable("TRUST_BUSY") from exc
        yield
    finally:
        os.close(fd)


def activate(*, trust, policy, previous_epoch):
    """Install a reviewed snapshot using the consumer's expected prior epoch."""
    require(type(previous_epoch) is int and 0 <= previous_epoch < MAX_EPOCH, "invalid prior epoch")
    candidate = read_policy(policy)
    directory = storage.directory(trust, create=previous_epoch == 0)
    path = directory / "current.json"
    with locked(directory, write=True):
        if previous_epoch == 0:
            require(not path.exists() and not path.is_symlink(), "already commissioned")
        elif read_policy(path)["epoch"] != previous_epoch:
            raise Denied("STALE_EPOCH")
        if candidate["epoch"] <= previous_epoch:
            raise Denied("EPOCH_ROLLBACK")
        # An operator must be able to install an emergency denial.
        check_time(candidate)
        data = canonical(candidate)
        storage.publish(path, data, replace=previous_epoch != 0)
    return dict(format=FORMAT, operation="activate", epoch=candidate["epoch"], policy=digest(data))


@contextmanager
def current(directory, *, prior=None, packet=None):
    with locked(directory):
        path = directory / "current.json"
        if not path.exists() and not path.is_symlink():
            raise Unavailable("TRUST_MISSING")
        policy = read_policy(path)
        eligible(policy, packet)
        if prior is not None and policy != prior:
            raise Unavailable("TRUST_CHANGED")
        yield policy
