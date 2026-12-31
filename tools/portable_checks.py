"""Offline S0 controls around the existing independent R0 replays."""

from tools import evidence, native, portable_bundle as portable, reproduction, verification
from tools.benchmark import phase
from tools.repository import require


def prepare(snapshot, packet):
    """Retain the original bytes alongside each migrated envelope before cold replay."""
    observed = reproduction.observe(snapshot, packet)
    pairs = {}
    with phase("s0.transport", plan=observed["plan"], packet=observed["packet"],
               report=observed["report"], entries=len(native.ENTRIES)):
        for entry in native.ENTRIES:
            bundle = evidence.canonical(snapshot["evaluations"][entry]["bundle"])
            original = portable.pack(bundle, extensions=[dict(name="x-note", critical=False, value=entry)])
            migrated = portable.migrate(original)
            require(portable.replay_required(original, migrated), "migration skipped replay")
            pairs[entry] = original, migrated
    return pairs


def _compare(pair, plan, actual):
    portable.compare(*pair, request=evidence.canonical(plan["request"]), graph=evidence.canonical(plan["graph"]),
                     bundle=evidence.canonical(actual["bundle"]), decision=evidence.canonical(actual["decision"]))


def check(pairs, snapshot, packet, plans):
    """Require the independent plan and fresh replay for every entry, including every candidate."""
    observed = reproduction.observe(snapshot, packet)
    require(set(pairs) == set(native.ENTRIES), "missing portable entry")
    require(observed["plan"] == verification._plan_id(plans), "changed portable plan")
    with phase("s0.compare", plan=observed["plan"], packet=observed["packet"],
               report=observed["report"], entries=len(native.ENTRIES)):
        for entry in native.ENTRIES:
            _compare(pairs[entry], plans[entry], snapshot["evaluations"][entry])


def reject_stale(pairs, revised, packet):
    """The same proof object can be valid again under a changed request. Its old bundle cannot."""
    reproduction.observe(revised, packet)
    for entry in native.ENTRIES:
        try:
            _compare(pairs[entry], revised["plans"][entry], revised["evaluations"][entry])
        except ValueError as exc:
            require(str(exc) == "different candidate bundle", "unexpected portable rejection")
        else:
            raise ValueError("portable bundle survived request drift")


def validate(rows):
    from tools.measurement_scope import linked

    phases = ("s0.transport", "s0.compare", "s4.reproduction")
    linked(rows, phases, digests=("plan", "packet", "report"), counts=("entries",))
    require(rows["s0.compare"]["entries"] == len(native.ENTRIES), "incomplete portable coverage")
