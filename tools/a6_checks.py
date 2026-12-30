"""Reviewed A6 input domains, independent reference functions and replay controls."""

from copy import deepcopy

from tools import a1, a5, a6, native, replay
from tools.evidence import canonical
from tools.repository import require


def advance(x, skip):
    return x if skip else x - 1 if x >= 251 else x + 5


def guarded(x, stop):
    # Return an out-of-range mathematical result for the oracle to classify.
    # Initializer, guard and selected arm can each fault independently.
    if stop or x == 127:
        return x + 1
    if x == 126:
        return 128
    return x + 3 if x >= -1 else x - 1


def linked(x, skip):
    if skip:
        return min(advance(x, False), 251)
    return 256 if x == 255 else min(x + 1, 240)


SPEC = {
    "clamp": ("u8", ("u8", "u8"), min),
    "advance": ("u8", ("u8", "bool"), advance),
    "guarded": ("i8", ("i8", "bool"), guarded),
    "linked": ("u8", ("u8", "bool"), linked),
    "tick": ("()", ("bool",), lambda _: 0),
}


def controls(rows):
    by_name = {row[0]: i for i, row in enumerate(rows)}
    # Both altered programs are well typed. Neither is the requested body.
    altered = deepcopy(rows)
    altered[by_name["advance"]][2].reverse()
    yield rows, altered
    altered = deepcopy(rows)
    altered[by_name["guarded"]][2].pop()
    yield rows, altered
    # Change both tables so these failures require actual typing or scope checks.
    for name, path, value in (
        ("advance", (2, 0, 1), [[a5.LOAD, 0]]),    # non-boolean guard
        ("advance", (2, 0, 2), [[a5.LOAD, 1]]),    # wrong return type
        ("clamp", (3,), []),                       # missing fallthrough
        ("guarded", (2, 0, 0), 2),                 # unsigned local
        ("guarded", (2, 1, 0), a6.GUARD + 1),      # unknown action
        ("linked", (2, 0, 2, 2), [a5.CALL, by_name["linked"]]),  # recursive edge
        ("tick", (2, 0, 1), [[a5.LOAD, 0], [a5.STORE, 1], [a5.LOAD, 0]]),
    ):
        altered = deepcopy(rows)
        node = altered[by_name[name]]
        for index in path[:-1]:
            node = node[index]
        node[path[-1]] = value
        yield altered, altered


def audit(work, isolated, rows):
    path = work / "expected.json"
    data = canonical(rows)
    require(len(data) <= native.MAX_PACKET, "oversized A6 table")
    for wanted, submitted in controls(rows):
        path.write_bytes(canonical(wanted))
        a1.replay_packet(work, isolated, "A6Replay.lean", canonical(submitted), "A6 table: kernel rejected proof")
    path.write_bytes(data)
    report = a1.replay_packet(work, isolated, "A6Replay.lean", data)
    require(type(report) is dict and set(report) == {"entries", "axioms"}
            and type(report["entries"]) is int and report["entries"] == len(rows)
            and replay.allowed_axioms(report["axioms"]), "incorrect guarded return audit")
    return report
