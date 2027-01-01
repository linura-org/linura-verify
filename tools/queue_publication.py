"""C5. Check versioned atomic publication and reuse against the projected Lean model."""

from collections import Counter
from hashlib import sha256
from itertools import product
from struct import iter_unpack, pack

from examples.fifo_history import pop, push
from tools import a1, a4, evidence, fifo_history, native, publication_source_map, replay
from tools.benchmark import phase
from tools.repository import require

EDGES = ("releaseReady", "acquireReady", "releaseFree", "acquireFree")
STRONG = (True,) * 4
ITEMS = bytes(range(256)) + bytes([255, 0])
PHASES = ("c5.handoff", "c5.coherence")
COUNTS = dict(forbidden=1716, violation=294, alias=294, fresh=113, invalid=6)
# A relaxed build might have identical observations on this host.
DRIVER = publication_source_map.DRIVER


def trial(edges, items, versions):
    n = len(versions)
    return dict(order=dict(zip(EDGES, edges, strict=True)), items=list(items),
                free=list(range(n)), ready=list(range(1, n + 1)), versions=list(versions))


def matrix():
    for edges in product((False, True), repeat=4):
        for size in range(4):
            for versions in product(range(size + 1), repeat=size):
                yield trial(edges, range(size + 1), versions)
                if size:
                    yield trial(edges, [0] * (size + 1), versions)
    pair = trial(STRONG, [0, 7, 7], [1, 2])
    yield dict(pair, ready=[1, 1])
    yield dict(pair, free=[0, 0])
    yield dict(pair, items=[0, 7])
    yield dict(pair, versions=[1, 3])
    yield dict(pair, ready=[1])
    yield dict(pair, free=[0])


def predecessors(order, n):
    """Expand all six events per round. Propagate ancestors in topological order."""
    before = {}

    def event(key, *parents):
        before[key] = set(parents)
        for parent in parents:
            before[key].update(before[parent])

    for i in range(n):
        ack = [("publish", i-1)] if i else []
        if i and order["releaseFree"] and order["acquireFree"]:
            ack.append(("return", i-1))
        event(("ack", i), *ack)
        event(("write", i), ("ack", i))
        event(("publish", i), ("write", i))
        ready = [("return", i-1)] if i else []
        if order["releaseReady"] and order["acquireReady"]:
            ready.append(("publish", i))
        event(("observe", i), *ready)
        event(("read", i), ("observe", i))
        event(("return", i), ("read", i))
    return before


def classify(case):
    fields = ("versions", "items", "ready", "free")
    if (type(case) is not dict or set(case) != {*fields, "order"}
            or type(case["order"]) is not dict or set(case["order"]) != set(EDGES)
            or any(type(v) is not bool for v in case["order"].values())
            or any(type(case[f]) is not list or not all(map(fifo_history.natural, case[f]))
                   for f in fields)):
        return "invalid"
    versions, items = case["versions"], case["items"]
    n = len(versions)
    if (len(items) != n+1 or case["ready"] != list(range(1, n+1))
            or case["free"] != list(range(n)) or any(v > n for v in versions)):
        return "invalid"
    before = predecessors(case["order"], n)
    for i, v in enumerate(versions):
        for j in range(n):
            if (("write", j) in before["read", i] and j+1 > v
                    or ("read", i) in before["write", j] and v >= j+1
                    or ("read", j) in before["read", i] and versions[j] > v):
                return "forbidden"
    queue = ()
    for i, v in enumerate(versions):
        queue = fifo_history.transition(1, queue, push(items[i+1]))
        queue = fifo_history.transition(1, queue, pop(items[v]))
        if queue is None:
            return "violation"
    return "fresh" if versions == case["ready"] else "alias"


def decode(data, items=ITEMS, *, edges=STRONG):
    require(type(data) is bytes and len(data) == 8 * len(items), "wrong C5 transcript size")
    require(edges == STRONG and all(type(v) is bool for v in edges), "unsupported C5 handoff")
    case = trial(edges, b"\0" + items, [])
    for ack, ready, word in iter_unpack("<HHI", data):
        version, value = divmod(word, 256)
        require(version <= len(items) and case["items"][version] == value, "wrong C5 payload")
        case["free"].append(ack)
        case["ready"].append(ready)
        case["versions"].append(version)
    require(classify(case) == "fresh", "unexpected C5 handoff")
    return case


def transcript(items=ITEMS):
    return b"".join(pack("<HHI", i, i+1, 256*(i+1) + v) for i, v in enumerate(items))


def driver(folder):
    files = a4.read_crate(folder)
    require(set(files) == {"handoff.rs"} and sha256(files["handoff.rs"]).hexdigest() == DRIVER,
            "changed C5 driver or ordering")
    return files["handoff.rs"]


def compare(expected, output):
    require(output == b"".join((row + "\n").encode("ascii") for row in expected),
            "C5 classification mismatch")


def scope(subject, raw, data):
    return dict(subject=subject, rounds=len(ITEMS), outcomes=dict(COUNTS), corpus=sha256(raw).hexdigest(),
                transcript=sha256(data).hexdigest())


def projections(source):
    """Tie the shared poll and two independent stores to C5 version witnesses."""
    controls = []
    for code, edges in publication_source_map.variants(source):
        # Without publication, the initial payload may be read. Without
        # reuse, the next payload may overwrite this one before it is read.
        versions = [2, 2] if all(edges[:2]) else [0, 2]
        distinct = trial(edges, [0, 1, 2], versions)
        equal = trial(edges, [0, 0, 0], versions)
        pair = [classify(distinct), classify(equal)]
        require(pair == (["forbidden"] * 2 if all(edges) else ["violation", "alias"]),
                "ineffective publication source control")
        controls.append(dict(source=sha256(code).hexdigest(), distinct=distinct, equal=equal,
                             uniform=all(edges)))
    require(len({c["source"] for c in controls}) == len(controls) == 8,
            "incomplete publication source inventory")
    return evidence.canonical(controls)


def sources(root):
    inputs = {f"lean/{name}.lean": (root / f"lean/{name}.lean").read_bytes()
              for name in ("FifoHistory", "QueuePublication", "QueuePublicationTests")}
    for name in ("tools/a1.py", "tools/a4.py", "tools/native.py", "tools/queue_publication.py",
                 "tools/fifo_history.py", "examples/fifo_history.py", "tools/publication_source_map.py"):
        inputs[name] = (native.ROOT / name).read_bytes()
    context = evidence.canonical([native.HOST, native.lean_pin(), native.rust_pin(), "2024", [0, 3], True])
    inputs["context"] = context
    inputs["driver"] = driver(native.ROOT / "profiles/publication")
    inputs["projection"] = projections(inputs["driver"])
    inputs["mapping"] = evidence.canonical(publication_source_map.map_source(
        publication_source_map.PROFILE, inputs["driver"]))
    return inputs


def validate(observed):
    inputs = sources(native.ROOT)
    subject = replay.identity(inputs)
    edges = publication_source_map.project(inputs["driver"])
    raw = evidence.canonical([*matrix(), trial(edges, b"\0" + ITEMS, range(1, len(ITEMS)+1))])
    expected = evidence.canonical(scope(subject, raw, transcript()))
    require(all(evidence.canonical(observed.get(p)) == expected for p in PHASES), "changed C5 measurements")


def exercise(compiler, root, work, run):
    work.mkdir()
    inputs = sources(root)
    source = inputs["driver"]
    subject = replay.identity(inputs)
    path = work / "items.bin"
    path.write_bytes(ITEMS)
    with phase(PHASES[0]) as details:
        slow, fast = a1.rust_outputs(run, work, source.decode("ascii").split("\n"), len(ITEMS)*8)
        require(slow == fast and path.read_bytes() == ITEMS and (work / "__driver.rs").read_bytes() == source,
                "C5 worker mismatch")
        observed = decode(slow, edges=publication_source_map.project(source))
        control = work / "variant.rs"
        for code, edges in publication_source_map.variants(source):
            if edges == STRONG:
                continue
            control.write_bytes(code)
            run("rustc", "--edition=2024", "--target", native.HOST, "--emit=metadata",
                "-C", "overflow-checks=yes", "--forbid", "unsafe_code", control, cwd=work)
            require(control.read_bytes() == code and path.read_bytes() == ITEMS,
                    "changed C5 ordering variant")
        cases = [*matrix(), observed]
        raw = evidence.canonical(cases)
        require(len(raw) <= evidence.MAX_RECORD, "oversized C5 cases")
        details.update(scope(subject, raw, slow))
    with phase(PHASES[1], **details):
        expected = list(map(classify, cases))
        require(Counter(expected) == COUNTS, "incomplete C5 controls")
        stage, build, _, execute = native.lean_tools(compiler, root / "lean", work)
        build("FifoHistory")
        build("QueuePublication")
        projection = work / "orders.json"
        projection.write_bytes(inputs["projection"])
        corpus = work / "publication.json"
        corpus.write_bytes(raw)
        output = execute(stage("QueuePublicationTests"), cwd=work, limit=evidence.MAX_RECORD)
        compare(expected, output)
        require(corpus.read_bytes() == raw and projection.read_bytes() == inputs["projection"]
                and all((work / name).read_bytes() == (native.ROOT / "lean" / name).read_bytes()
                        for name in ("FifoHistory.lean", "QueuePublication.lean", "QueuePublicationTests.lean")),
                "changed C5 cases or proof")
        print("C5 checked all eight source order combinations.", flush=True)
    require(sources(native.ROOT) == inputs, "changed C5 inputs")
    print(f"C5 checked {len(cases)} cases including {len(ITEMS)} observed handoffs.", flush=True)
