"""Bounded allocation identity and aliasing checks for the B5 audit.

This is a diagnostic model.  It does not infer Rust provenance or qualify an
unsafe implementation.  It records the obligations that a concrete mapping
must preserve and rejects traces that would make those obligations ambiguous.
"""

from dataclasses import dataclass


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
    """Validate a finite allocation trace and return its final live objects.

    Events are tuples of ``(operation, object, value)``.  Supported operations
    are ``alloc(size)``, ``shared``, ``mutable``, ``release``, ``realloc(size)``,
    and ``write``.  A reference carries the current generation, so a stale
    reference cannot silently become valid after reallocation.
    """
    if not isinstance(events, tuple) or not events:
        _fail("empty or non-tuple trace")
    objects = {}
    next_generation = 1
    for event in events:
        if not isinstance(event, tuple) or not 1 <= len(event) <= 3:
            _fail("malformed event")
        if type(event[0]) is not str:
            _fail("invalid operation type")
        op = event[0]
        if op == "alloc":
            if (len(event) != 3 or type(event[1]) is not str or event[1] in objects
                    or type(event[2]) is not int or event[2] <= 0):
                _fail("invalid allocation")
            objects[event[1]] = Allocation(next_generation, event[2])
            next_generation += 1
        elif op in {"shared", "mutable", "write", "release", "realloc"}:
            if len(event) < 2 or type(event[1]) is not str or event[1] not in objects:
                _fail("unknown allocation")
            name = event[1]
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
                if len(event) != 3 or type(event[2]) is not str or event[2] not in {"shared", "mutable", "owner"}:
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
            else:
                if len(event) != 3 or type(event[2]) is not int or event[2] <= 0:
                    _fail("invalid reallocation")
                if obj.shared or obj.mutable:
                    _fail("reallocation with live aliases")
                obj.generation = next_generation
                obj.size = event[2]
                next_generation += 1
        else:
            _fail("unknown operation")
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
