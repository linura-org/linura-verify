"""Bounded model for exclusive mutable slice references.

This model checks ownership and alias exclusion for one owner incarnation. It
does not claim to prove Rust lifetime inference or unsafe code.
"""

from dataclasses import dataclass
from hashlib import sha256

from tools.evidence import canonical

FORMAT = "linura-verify.mutable-views/v1"
MAX_OWNER = 256


@dataclass(frozen=True)
class Lease:
    owner: int
    serial: int
    start: int
    count: int


@dataclass(frozen=True)
class Owner:
    identity: int
    data: tuple
    alive: bool = True
    next: int = 0
    leases: tuple = ()


def initial(identity, data):
    if type(identity) is not int or identity < 0:
        raise ValueError("invalid owner identity")
    if type(data) not in (tuple, list) or len(data) > MAX_OWNER:
        raise ValueError("invalid owner data")
    if any(type(value) is not int or not 0 <= value <= 255 for value in data):
        raise ValueError("invalid owner byte")
    return Owner(identity, tuple(data))


def _valid_range(owner, start, count):
    if type(start) is not int or type(count) is not int or start < 0 or count < 0:
        raise ValueError("invalid mutable range")
    return start <= len(owner.data) and count <= len(owner.data) - start


def _overlap(left, right):
    return (left.count > 0 and right.count > 0 and left.start < right.start + right.count
            and right.start < left.start + left.count)


def _lease(owner, token):
    # Retain the issued object across immutable successor states. Matching
    # numbers alone cannot distinguish a copy or an independent history.
    if not owner.alive or type(token) is not Lease or token.owner != owner.identity:
        return None
    return next((item for item in owner.leases if item is token), None)


def acquire(owner, start, count):
    if not owner.alive or not _valid_range(owner, start, count):
        return None, owner
    candidate = Lease(owner.identity, owner.next, start, count)
    if any(_overlap(candidate, live) for live in owner.leases):
        return None, owner
    return candidate, Owner(owner.identity, owner.data, True, owner.next + 1,
                            (*owner.leases, candidate))


def read(owner, token, index):
    live = _lease(owner, token)
    if live is None or type(index) is not int or not 0 <= index < live.count:
        return None
    return owner.data[live.start + index]


def write(owner, token, index, value):
    live = _lease(owner, token)
    if live is None or type(index) is not int or not 0 <= index < live.count:
        return None
    if type(value) is not int or not 0 <= value <= 255:
        raise ValueError("invalid mutable byte")
    data = list(owner.data)
    data[live.start + index] = value
    return Owner(owner.identity, tuple(data), owner.alive, owner.next, owner.leases)


def update(owner, index, value):
    if owner.leases:
        return None
    if not owner.alive or type(index) is not int or not 0 <= index < len(owner.data):
        return None
    if type(value) is not int or not 0 <= value <= 255:
        raise ValueError("invalid mutable byte")
    data = list(owner.data)
    data[index] = value
    return Owner(owner.identity, tuple(data), True, owner.next, ())


def release(owner, token):
    live = _lease(owner, token)
    if live is None:
        return None
    return Owner(owner.identity, owner.data, owner.alive, owner.next,
                 tuple(item for item in owner.leases if item is not live))


def close(owner):
    if owner.leases or not owner.alive:
        return None
    return Owner(owner.identity, owner.data, False, owner.next, ())


def subject(owner):
    return sha256(canonical({
        "format": FORMAT, "identity": owner.identity, "data": owner.data,
        "alive": owner.alive, "next": owner.next,
        "leases": [(x.owner, x.serial, x.start, x.count) for x in owner.leases],
    })).hexdigest()
