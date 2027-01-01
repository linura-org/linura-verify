"""Model the boundary between shared and mutable loans.

The model is diagnostic: it records the borrower's required exclusion and does
not replace the Rust compiler or claim general lifetime inference.
"""

from itertools import product

from tools.repository import require

KINDS = ("shared", "mutable")
OPERATIONS = ("acquire", "release", "update")
EXPECTED = {
    ("shared", "mutable"): "rejected",
    ("mutable", "shared"): "rejected",
    ("shared", "release", "mutable"): "accepted",
    ("mutable", "release", "shared"): "accepted",
    ("shared", "update"): "rejected",
    ("mutable", "update"): "rejected",
}


def inspect(events):
    require(type(events) is tuple and 1 <= len(events) <= 3, "invalid loan route")
    live = None
    for event in events:
        require(event in KINDS + OPERATIONS, "unknown loan event")
        if event in KINDS:
            if live is not None:
                return "rejected"
            live = event
        elif event == "release":
            require(live is not None, "release without loan")
            live = None
        else:
            if live is not None:
                return "rejected"
    return "accepted"


def corpus():
    rows = {}
    for first, second in product(KINDS, repeat=2):
        rows[(first, second)] = inspect((first, second))
    for kind in KINDS:
        rows[(kind, "release", "shared" if kind == "mutable" else "mutable")] = inspect(
            (kind, "release", "shared" if kind == "mutable" else "mutable"))
        rows[(kind, "update")] = inspect((kind, "update"))
    require(rows == EXPECTED, "mixed loan corpus drift")
    return rows


def controls():
    return {
        "valid": "drop(shared); mutable();",
        "shared_then_mutable": "let shared = shared(); let mutable = mutable();",
        "mutable_then_shared": "let mutable = mutable(); let shared = shared();",
        "update_shared": "let shared = shared(); update_owner();",
        "update_mutable": "let mutable = mutable(); update_owner();",
    }
