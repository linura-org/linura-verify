"""Feed actual H1 consumer and timing observations through the H5 accounting rules."""

from hashlib import sha256
import json

from tools import h1, h5, native, replay
from tools.benchmark import comparable
from tools.repository import require


def report(record):
    """I1 first requires complete unique phases, valid durations and H1 validation."""
    phases = {row["phase"]: row for row in record["measurements"]}
    details = {name: row["details"] for name, row in phases.items()}
    checker = native.model_policy(native.ROOT, native.ROOT / "lean")
    # H1 checks one packet containing all three ordered roots, including the refutation.
    contract = sha256(json.dumps(replay.ROOTS, separators=(",", ":")).encode("ascii")).hexdigest()
    goal = replay.identity({"checker": checker.encode(), "roots": contract.encode()})
    deadline = h1.SECONDS * 10**9
    context = dict(checker=checker, contract=contract, goals=[goal], seed="fixed-h1",
                   held_out=False, strategies=["authored", "scripted"],
                   budget=dict(elapsed_ns=2 * deadline, inference_tokens=0,
                               inference_microusd=0, proof_bytes=h1.BYTE_LIMIT))
    required = set()

    def duration(name, expected):
        required.add(name)
        require(name in phases and comparable(details[name]) == comparable(expected),
                f"missing or changed observation in {name}")
        return phases[name]["wall_ns"]

    records, observations = [], {}
    for label in context["strategies"]:
        run = "h1." + label
        require(details[run]["policy"] == checker, "H1 policy changed")
        rows = []
        for number, item in enumerate(details[run]["attempts"], 1):
            unsigned = dict(packet=item["packet"], proof_bytes=item["proof_bytes"])
            require(type(item["proof_bytes"]) is int and 0 < item["proof_bytes"] <= native.MAX_PACKET
                    and comparable(item) == comparable(dict(number=number, parent=number - 1 or None,
                                                             reason=item["reason"], **unsigned)),
                    "wrong H1 attempt lineage or size")
            exported = duration(f"h5.{label}.export.{number}", unsigned)
            checked = dict(policy=checker, reason=item["reason"], **unsigned)
            elapsed = duration(f"h5.{label}.check.{number}", checked)
            key = (checker, contract, goal, item["packet"])
            observation = details[f"h5.{label}.check.{number}"]
            observations[key] = (observation["reason"], observation["proof_bytes"])
            rows.append(dict(goal=goal, number=number, status=h5.OUTCOMES[item["reason"]],
                             reason=item["reason"], elapsed_ns=exported + elapsed, replay_ns=elapsed,
                             inference_tokens=0, inference_microusd=0, **unsigned))

        offline = "h1.offline" if label == "scripted" else "h5.authored.offline"
        confirmation = duration(offline, checked)
        if label == "authored":
            require(comparable(unsigned) == comparable(details["m0.cold"]), "H1 baseline changed")
        search = phases[run]["wall_ns"]
        require(sum(r["elapsed_ns"] for r in rows) <= search <= deadline and 0 < confirmation <= deadline,
                "H1 time outside search or confirmation bounds")
        rows[-1]["elapsed_ns"] += confirmation
        rows[-1]["replay_ns"] += confirmation
        records.append(dict(format=h5.FORMAT, context=context, strategy=label, attempts=rows,
                            elapsed_ns=search + confirmation, human_effort_ns=None))
    require(all(name in required for name in phases if name.startswith("h5.")), "extra H5 measurement")
    return h5.calibrate(records, expected=context, replays=observations)
