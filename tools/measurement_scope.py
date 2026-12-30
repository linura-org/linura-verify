"""Within-run consistency of experimental I1 measurements. No verdicts or proof inputs."""

from tools import trust
from tools.repository import require


def linked(rows, names, *, digests=(), counts=()):
    """Compare only shared dimensions. Different passes have different checkers."""
    first = None
    for name in names:
        row = rows.get(name)
        require(type(row) is dict and all(trust.identity(row.get(k)) for k in digests)
                and all(type(row.get(k)) is int and row[k] > 0 for k in counts),
                f"missing or invalid scope in {name}")
        values = tuple(row[k] for k in (*digests, *counts))
        require(first is None or first == values, f"inconsistent scope in {name}")
        first = values


def validate(rows):
    from tools.a1 import PAIRS

    source = ("a1.produce", "a1.replay")
    stack = ("f1.lower", "f1.replay")
    machine = ("f4.lower", "f4.controls", "f4.replay")
    linked(rows, source + stack, digests=("subject",), counts=("entries",))
    linked(rows, (source[1],) + stack + machine, digests=("packet",), counts=("entries",))
    linked(rows, stack + machine, digests=("stack",))
    linked(rows, stack, digests=("checker",))
    linked(rows, machine, digests=("checker", "machine"))
    linked(rows, ("f4.lower",), counts=("pairs",))
    require(rows["f4.lower"]["pairs"] == (rows["a1.replay"]["entries"] + 2) * PAIRS,
            "incomplete F4 pair corpus")
    for profile in ("a5", "a6"):
        linked(rows, (profile + ".extract", profile + ".replay"), counts=("entries",))
        linked(rows, (profile + ".corpus", profile + ".replay"), digests=("subject",))
        linked(rows, (profile + ".corpus",), counts=("cases",))
    linked(rows, ("a5.replay", "f3.mutations", "f3.replay"), digests=("subject",))
    linked(rows, ("m0.cold", "e1.traces"), digests=("packet",))
    linked(rows, ("e1.traces",), counts=("controls",))
    require(rows["e1.traces"]["controls"] == 2, "missing E1 trace controls")
    linked(rows, ("e1.rust",), digests=("program", "input", "expected"), counts=("frames",))
