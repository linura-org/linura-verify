"""E3 complete-frame monitor with abstract ticks. Build diagnostics only."""

from hashlib import sha256
from itertools import product

from tools import measurement_scope, meter, native, replay
from tools.benchmark import phase
from tools.repository import require


ROOTS = ("Replay.monitor", "Replay.stale", "Replay.fenced", "Replay.retained")


def audit(rows):
    require(type(rows) is list and len(rows) == len(ROOTS), "missing E3 replay result")
    for row, name in zip(rows, ROOTS, strict=True):
        require(type(row) is dict and set(row) == {"root", "axioms"} and row["root"] == name
                and replay.allowed_axioms(row["axioms"]), "unexpected E3 finding")


def checker(path):
    modules = (*native.MODEL_MODULES, "ProofReplay", "Meter", "MeterStream", "MeterMonitor",
               "MeterTransport", "MeterMonitorReplay")
    return replay.identity({m: (path / f"{m}.lean").read_bytes() for m in modules})


def prove(stage, build, checked, work, packet):
    with phase("e3.monitor", packet=sha256(packet).hexdigest(), controls=2, roots=list(ROOTS)) as details:
        build("MeterMonitor")
        build("MeterTransport")
        stage("MeterMonitorReplay")
        details["checker"] = checker(work)
        checked("MeterMonitorReplay")
        audit(replay.read_inventory(work))


def restart(epoch=1, tick=2, expires=4, *, granted=True, ready=True):
    return epoch, tick, granted, ready, 0, expires, 0, 0


def send(sequence=0, tag=1, data=7, *, epoch=1, tick=3, granted=True, ready=True):
    return epoch, tick, granted, ready, 1, sequence, tag, data


def cases():
    yield ()
    yield restart(), send(tick=4)
    yield (send(epoch=0, tick=0), restart(granted=False), restart(), restart(2, 2, 4),
           send(epoch=2, tick=4), restart(3, 3, 9))
    yield (restart(), send(), send(1, 0), send(2, granted=False), send(2),
           restart(tick=3, expires=8), restart(2, 4, 8), send(tag=3, data=0, epoch=2, tick=5))
    yield (restart(), *(send(n, data=1) for n in range(256)), send())
    yield restart(255, 254, 255), send(epoch=255, tick=254), restart(0, 255, 255)
    # Start active and vary three consecutive attempts, including failed restarts.
    choices = (restart(), restart(2, 3, 5), restart(2, 3, 3), restart(2, 3, 6, ready=False),
               send(), send(1), send(2, tag=2), send(0, 0, 1), send(ready=False),
               send(granted=False), send(epoch=2), send(epoch=2, tick=4), send(tick=1), send(tick=4))
    for suffix in product(choices, repeat=3):
        yield (restart(), *suffix)


def observations(events, *, stale=False):
    """Project complete frames, run the E1 oracle once and insert the withheld positions."""
    high_epoch = high_tick = 0
    lease = None
    frames = bytearray()
    states = []
    for epoch, tick, granted, ready, op, arg, tag, data in events:
        live = granted and ready and high_tick <= tick
        if op == 0:
            lease = (arg, 0) if live and epoch > high_epoch and tick < arg else None
        elif lease is not None:
            expires, slot = lease
            live = live and epoch == high_epoch and slot == arg and (high_tick if stale else tick) < expires
            lease = (expires, slot + 1) if live else None
        high_epoch = max(high_epoch, epoch)
        high_tick = max(high_tick, tick)
        if lease is not None:
            frames.extend((tag, data) if op else (0, 0))
        expires, slot = lease or (0, 0)
        states.append((high_epoch, high_tick, expires, slot))
    replies = iter(meter.simulate(frames))
    output = bytearray()
    for epoch, tick, expires, slot in states:
        output.extend((next(replies), next(replies)) if expires else (2, 0))
        output.extend((epoch, tick, expires))
        output.extend(slot.to_bytes(2, "little"))
    return bytes(output)


def encode(events):
    return len(events).to_bytes(2, "little") + b"".join(map(bytes, events))


RUST = ("profiles/meter/monitor.rs", "profiles/meter/attempts.rs")


def exercise(root, work, run):
    inputs = meter.rust_inputs(root, (meter.DEVICE, *RUST))
    corpus = list(cases())
    data = b"".join(map(encode, corpus))
    expected = b"".join(map(observations, corpus))
    stale = b"".join(observations(c, stale=True) for c in corpus)
    require(0 < len(stale) == len(expected) <= native.MAX_PACKET and 0 < len(data) <= native.MAX_PACKET,
            "invalid E3 corpus")
    with phase("e3.rust", cases=len(corpus), attempts=sum(map(len, corpus)), device=meter.device_id(inputs),
               program=replay.identity(inputs), input=sha256(data).hexdigest(),
               expected=sha256(expected).hexdigest(), stale=sha256(stale).hexdigest()) as details:
        meter.compare_rust(root, work, run, inputs, *RUST, "attempts.bin", data, expected, stale,
                           b"a.tick < self.expires", b"self.tick < self.expires")
        from tools import meter_transport
        details["fragments"] = meter_transport.exercise(root, work / "fragments", run)


def validate(rows):
    measurement_scope.linked(rows, ("e1.traces", "e3.monitor"), digests=("packet",))
    measurement_scope.linked(rows, ("e3.monitor",), digests=("checker",), counts=("controls",))
    measurement_scope.linked(rows, ("e1.rust", "e3.rust"), digests=("device",))
    measurement_scope.linked(rows, ("e3.rust",), digests=("program", "input", "expected", "stale"),
                             counts=("cases", "attempts"))
    run = rows["e3.rust"]
    require(rows["e3.monitor"]["controls"] == 2 and rows["e3.monitor"].get("roots") == list(ROOTS)
            and rows["e3.monitor"]["checker"] == checker(native.ROOT / "lean")
            and run["expected"] != run["stale"]
            and run["cases"] == 2750 and run["attempts"] == 11253, "incomplete E3 measurements")
    from tools import meter_transport
    meter_transport.validate(rows)
