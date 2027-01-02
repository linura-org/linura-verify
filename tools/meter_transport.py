"""E3 stamped fragments. Replay against the complete-frame monitor."""

from hashlib import sha256
from itertools import product

from tools import meter, meter_monitor as monitor, native, replay
from tools.evidence import canonical
from tools.repository import require

RUST = ("profiles/meter/transport.rs", "profiles/meter/fragments.rs")
FENCE = "7bdda7df7dc6e2c04ac9bced66a14637cf25c67b42c6ecc64ec9b109098d5a44"
EDITS = {
    "retained": (b"self.pending = None;", b""),
    "epoch": (b"h.epoch == s.epoch && ", b""),
    "slot": (b" && h.slot == slot", b""),
    "missing": (b"s.granted && header.is_some()", b"s.granted"),
    "reuse": (b".take()", b".as_ref().copied()"),
}


def header(epoch=1, slot=0, tag=1):
    return epoch, 0, 0, 0, 2, slot, tag, 0


def finish(slot=0, data=7, **sample):
    return monitor.send(slot, 0, data, **sample)


def cases():
    restart = monitor.restart
    yield ()
    yield (header(),)
    yield header(), restart(), finish()
    yield restart(), header(), restart(2, 3, 5), finish(epoch=2)
    yield restart(), header(), restart(2, 3, 5, granted=False), finish(epoch=2)
    yield restart(), header(), finish(tick=4), header(), finish()
    yield restart(), header(tag=255), finish(), header(slot=1), finish(1)
    yield restart(), header(), finish(epoch=7, tick=8), restart(7, 9, 10), restart(8, 10, 11)
    yield (restart(), *(x for n in range(256) for x in (header(slot=n), finish(n, 1))),
           header(), finish(), restart(2, 3, 6), header(2), finish(epoch=2))
    choices = (restart(), restart(2, 3, 6), restart(2, 3, 6, ready=False),
               header(), header(2), header(slot=1), header(tag=2), header(tag=0),
               finish(), finish(1), finish(epoch=2), finish(tick=4), finish(granted=False))
    for suffix in product(choices, repeat=3):
        yield (restart(), *suffix)


def observations(events, mode="exact"):
    require(mode in ("exact", *EDITS), "unknown fragment policy")
    pending = None
    attempts, history = [], []
    for epoch, tick, granted, ready, op, arg, tag, data in events:
        if op == 2:
            pending = (epoch, arg, tag)
        elif op == 0:
            attempts.append(monitor.restart(epoch, tick, arg, granted=granted, ready=ready))
            if mode != "retained":
                pending = None
        else:
            require(op == 1, "invalid fragment operation")
            match = (pending is not None and (pending[0] == epoch or mode == "epoch")
                     and (pending[1] == arg or mode == "slot"))
            attempts.append(monitor.send(arg, pending[2] if match else 0, data, epoch=epoch, tick=tick,
                                         granted=granted and (match or mode == "missing"), ready=ready))
            if mode != "reuse":
                pending = None
        history.append((op, pending))
    frames = monitor.observations(attempts)
    pos, state, output = 0, bytes(5), bytearray()
    for op, saved in history:
        if op == 2:
            output.extend((3, 0))
            output.extend(state)
        else:
            output.extend(frames[pos:pos+7])
            state = frames[pos+2:pos+7]
            pos += 7
        output.extend((1, *saved) if saved is not None else bytes(4))
    require(pos == len(frames) and len(output) == 11 * len(events), "unconsumed fragment result")
    return bytes(output)


def prepare(root):
    corpus = list(cases())
    data = b"".join(map(monitor.encode, corpus))
    events = sum(map(len, corpus))
    headers = sum(e[4] == 2 for c in corpus for e in c)
    inputs = meter.rust_inputs(root, (meter.DEVICE, monitor.RUST[0], *RUST))
    core = meter.rust_inputs(root, (meter.DEVICE, *monitor.RUST))
    require(all(core[name] == inputs[name] for name in core if name != monitor.RUST[1]),
            "detached transport monitor")
    code = inputs[RUST[0]]
    require(sha256(code).hexdigest() == FENCE, "unapproved transport")
    raw = {name: b"".join(observations(c, name) for c in corpus) for name in ("exact", *EDITS)}
    require(len(set(raw.values())) == len(raw) and 0 < 11 * events <= native.MAX_PACKET
            and 0 < len(data) <= native.MAX_PACKET, "ineffective transport controls")
    changes, controls = {}, []
    for name, (site, changed) in EDITS.items():
        require(code.count(site) == 1, "missing fragment edit")
        controls.append((code.replace(site, changed), raw[name]))
        # Count divergences in monitor results and pending state separately.
        def differing(start, stop):
            return sum(raw[name][k+start:k+stop] != raw["exact"][k+start:k+stop]
                       for k in range(0, len(raw[name]), 11))
        changes[name] = [differing(0, 7), differing(7, 11)]
    require((len(corpus), events, headers) == (2206, 9333, 2802) and
            changes == dict(retained=[2, 438], epoch=[26, 0], slot=[23, 0], missing=[366, 0], reuse=[0, 1038]),
            "changed fragment coverage")
    scope = dict(monitor=replay.identity(core), program=replay.identity(inputs),
                 input=sha256(data).hexdigest(), traces=replay.identity(raw),
                 edits=replay.identity({k: v[0] for k, v in zip(EDITS, controls, strict=True)}),
                 changes=changes, events=events, headers=headers, cases=len(corpus))
    return inputs, data, raw["exact"], controls, scope


def validate(rows):
    run = rows["e3.rust"]
    inputs, _, _, _, scope = prepare(native.ROOT)
    require(scope["monitor"] == run["program"] and run["device"] == meter.device_id(inputs)
            and canonical(run.get("fragments")) == canonical(scope), "detached fragment replay")


def exercise(root, work, run):
    inputs, data, expected, controls, scope = prepare(root)
    meter.compare_variants(root, work, run, inputs, *RUST, "fragments.bin", data, expected, controls)
    require(prepare(root)[-1] == scope, "changed fragment subject")
    print("Meter transport", scope, flush=True)
    return scope
