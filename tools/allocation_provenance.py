"""Bounded allocation identity and aliasing checks for the B5 audit.

This is a diagnostic model.  It does not infer Rust provenance or qualify an
unsafe implementation.  It records the obligations that a concrete mapping
must preserve and rejects traces that would make those obligations ambiguous.
"""

from dataclasses import dataclass

MAX_EVENTS = 4096
MAX_SIZE = 2**64 - 1
MAX_NAME = 64
ARITY = {"alloc": 3, "realloc": 3, "release": 3, "shared": 2, "mutable": 2, "write": 2}
MAX_OPERATION = max(map(len, ARITY))


class ProvenanceError(ValueError):
    """A trace violates an allocation or aliasing obligation."""


@dataclass
class Allocation:
    generation: int
    size: int
    shared: int = 0
    mutable: bool = False
    live: bool = True


def _fail(message):
    raise ProvenanceError(message)


def audit(events):
    """Replay an event prefix and retain both live and released objects.

    Events refer only to the current object by name. No external handle
    or stale generation is representable. Mapping pointers to these
    events requires a separate generation and alias check.
    """
    if type(events) is not tuple or not 1 <= len(events) <= MAX_EVENTS:
        _fail("invalid trace type or length")
    objects = {}
    next_generation = 1
    for event in events:
        if type(event) is not tuple or not event or type(event[0]) is not str:
            _fail("malformed event")
        op = event[0]
        if len(op) > MAX_OPERATION or op not in ARITY or len(event) != ARITY[op]:
            _fail("unknown operation or wrong argument count")
        name = event[1]
        if (type(name) is not str or not 1 <= len(name) <= MAX_NAME or not name.isascii()
                or not name.isprintable() or name.strip() != name):
            _fail("invalid allocation name")
        if op in ("alloc", "realloc") and (type(event[2]) is not int or not 1 <= event[2] <= MAX_SIZE):
            _fail("invalid allocation size")
        if op == "alloc":
            if name in objects:
                _fail("reused allocation name")
            objects[name] = Allocation(next_generation, event[2])
            next_generation += 1
            continue
        if name not in objects:
            _fail("unknown allocation")
        obj = objects[name]
        if not obj.live:
            _fail("use after release")
        if op == "shared":
            if obj.mutable:
                _fail("shared alias while mutable alias is live")
            obj.shared += 1
        elif op == "mutable":
            if obj.mutable or obj.shared:
                _fail("mutable alias while another alias is live")
            obj.mutable = True
        elif op == "write":
            if not obj.mutable or obj.shared:
                _fail("write without exclusive current alias")
        elif op == "release":
            if type(event[2]) is not str or event[2] not in ("shared", "mutable", "owner"):
                _fail("invalid release kind")
            kind = event[2]
            if kind == "shared":
                if obj.shared == 0:
                    _fail("release without shared alias")
                obj.shared -= 1
            elif kind == "mutable":
                if not obj.mutable:
                    _fail("release without mutable alias")
                obj.mutable = False
            else:
                if obj.shared or obj.mutable:
                    _fail("owner release with live aliases")
                obj.live = False
        elif op == "realloc":
            if obj.shared or obj.mutable:
                _fail("reallocation with live aliases")
            obj.generation = next_generation
            obj.size = event[2]
            next_generation += 1
    return {name: (obj.generation, obj.size, obj.live, obj.shared, obj.mutable)
            for name, obj in objects.items()}


CORPUS = (
    ("alloc", "buf", 8), ("shared", "buf"), ("release", "buf", "shared"),
    ("mutable", "buf"), ("write", "buf"), ("release", "buf", "mutable"),
    ("realloc", "buf", 16), ("release", "buf", "owner"),
)


def corpus():
    """Return the reviewed positive trace and its terminal identity."""
    result = audit(CORPUS)
    if result["buf"] != (2, 16, False, 0, False):
        _fail("provenance corpus drift")
    return result


def controls():
    """Adversarial traces that must remain rejected by any mapping."""
    return {
        "shared_mutable": CORPUS[:2] + (("mutable", "buf"),),
        "mutable_shared": (("alloc", "buf", 8), ("mutable", "buf"), ("shared", "buf")),
        "use_after_release": (("alloc", "buf", 8), ("release", "buf", "owner"), ("write", "buf")),
        "realloc_with_alias": (("alloc", "buf", 8), ("shared", "buf"), ("realloc", "buf", 16)),
        "mutable_mutable": (("alloc", "buf", 8), ("mutable", "buf"), ("mutable", "buf")),
        "shared_write": CORPUS[:2] + (("write", "buf"),),
        "owner_with_alias": CORPUS[:2] + (("release", "buf", "owner"),),
        "stale_tag": CORPUS[:7] + (("mutable", "buf"), ("write", "buf", 1)),
        "double_release": (("alloc", "buf", 8), ("release", "buf", "owner"), ("release", "buf", "owner")),
    }


def validate_controls():
    for name, trace in controls().items():
        try:
            audit(trace)
        except ProvenanceError:
            continue
        _fail(f"control accepted: {name}")
    return True


def audit_handles(events):
    """Refine a single owner's prefix with generations and linear alias names.

    Every triple carries the *input* generation (zero before creation).
    The last field is a fresh serial, a prior serial, a size or zero on drop.
    The original audit remains responsible for allocation state and sizes.
    """
    if type(events) is not tuple or not 1 <= len(events) <= MAX_EVENTS:
        _fail("invalid trace type or length")
    projected = []
    readers = set()
    writer = None
    issued = epoch = 0
    closed = False
    for index, event in enumerate(events):
        if (type(event) is not tuple or len(event) != 3 or type(event[0]) is not str
                or type(event[1]) is not int or type(event[2]) is not int):
            _fail("malformed handle event")
        op, generation, arg = event
        if closed or generation != epoch or (op == "alloc") != (index == 0):
            _fail("inactive or stale allocation")
        if op in ("alloc", "grow", "drop"):
            if readers or writer is not None:
                _fail("owner with live handles")
            if op == "drop":
                if arg != 0:
                    _fail("unexpected drop argument")
                closed = True
                item = ("release", "buf", "owner")
            else:
                epoch += 1
                item = ("alloc" if op == "alloc" else "realloc", "buf", arg)
        elif op in ("share", "borrow"):
            if arg != issued + 1 or writer is not None or (op == "borrow" and readers):
                _fail("nonfresh or conflicting handle")
            issued += 1
            if op == "share":
                readers.add(arg)
                item = ("shared", "buf")
            else:
                writer = arg
                item = ("mutable", "buf")
        elif op == "finish" and arg in readers:
            readers.remove(arg)
            item = ("release", "buf", "shared")
        elif op == "write" and arg == writer:
            item = ("write", "buf")
        elif op == "close" and arg == writer:
            writer = None
            item = ("release", "buf", "mutable")
        else:
            _fail("unknown operation or inactive handle")
        projected.append(item)
    return audit(tuple(projected))["buf"]
