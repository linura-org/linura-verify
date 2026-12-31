"""Offline unary byte conformance across checked, adjacent I6 domains."""

import json

from tools import a1, a5, f3, i4, i6, measurement_scope, native, storage, trust
from tools.benchmark import phase
from tools.evidence import canonical
from tools.repository import require

EXTRA = ("tools/i7.py", "tools/measurement_scope.py", "lean/I7.lean", "lean/I7Tests.lean", "lean/I7Replay.lean")
FORMAT = "linura-verify.partition-conformance/v1"
PHASES = ("i7.controls", "i7.replay")


def band(b):
    return type(b) is list and len(b) == 2 and all(type(x) is int for x in b) and 0 <= b[0] <= b[1] < 256


def validate_case(case):
    require(type(case) is dict and set(case) == {"entry", "input", "result", "intervals"}
            and i4.token(case["entry"]) and band(case["input"]) and band(case["result"])
            and type(case["intervals"]) is list and 1 <= len(case["intervals"]) <= 16, "invalid I7 case")
    start, last = case["input"]
    for span in case["intervals"]:
        require(band(span) and span[0] == start and span[1] - start < i6.LIMIT, "invalid I7 partition")
        start = span[1] + 1
    require(start == last + 1, "incomplete I7 domain")


def prepare(checker, files, image, cases):
    """Build the complete request from consumer-selected source, image and contracts."""
    require(trust.identity(checker) and type(image) is bytes and type(cases) is list and 1 <= len(cases) <= 4,
            "invalid I7 batch")
    for case in cases:
        validate_case(case)
    plan = a5.extract(files, sorted({case["entry"] for case in cases}))
    rows = plan["program"]
    f3.inspect(image, rows)
    scope = dict(checker=checker, subject=trust.digest(canonical(plan)), image=trust.digest(image))
    positions = {row[0]: i for i, row in enumerate(rows)}
    queries = []
    for case in cases:
        i = positions[case["entry"]]
        require(rows[i][1] == [2, 2], "expected unary byte entry")
        key = trust.digest(canonical([FORMAT, scope, i, case]))
        queries.append(dict(case, index=i, key=key))
    require(len({q["key"] for q in queries}) == len(queries), "duplicate I7 goal")
    request = dict(table=canonical(rows).decode("ascii"), queries=queries)
    packet = canonical(request)
    require(len(packet) <= native.MAX_PACKET, "oversized I7 packet")
    scope.update(packet=trust.digest(packet), goals=len(queries), intervals=sum(len(q["intervals"]) for q in queries),
                 points=sum(q["input"][1] - q["input"][0] + 1 for q in queries))
    return request, scope


def contract(domain, result):
    return dict(formula="ranges", inputs=[["u8", *map(str, domain)]], result=["u8", *map(str, result)])


def audit(queries, rows):
    require(type(rows) is list and len(rows) == len(queries) > 0, "missing I7 results")
    results = []
    for q, row in zip(queries, rows, strict=True):
        require(type(row) is dict and set(row) == {"key", "axioms", "witness", "parts"}
                and type(row["parts"]) is list and len(row["parts"]) == len(q["intervals"]), "wrong I7 sheet")
        first = None
        for part, span in zip(row["parts"], q["intervals"], strict=True):
            require(type(part) is list and len(part) == 2 and canonical(part[0]) == canonical(span),
                    "wrong I7 interval")
            if part[1] is not None:
                i6.witness(part[1], contract(span, q["result"]))
                if first is None:
                    first = part[1]
        require(canonical(first) == canonical(row["witness"]), "wrong I7 aggregate")
        report = i6.audit(q, {k: row[k] for k in ("key", "axioms", "witness")}, contract(q["input"], q["result"]))
        results.append(dict(report, entry=q["entry"], result=q["result"], parts=row["parts"]))
    return results


def validate(observed):
    measurement_scope.linked(observed, PHASES, digests=("checker", "subject", "image", "packet"),
                             counts=("goals", "intervals", "points"))
    row = observed["i7.replay"]
    require((row["goals"], row["intervals"], row["points"]) == (4, 32, 1024), "incomplete I7 experiment")


def fixture():
    files = {"lib.rs": b"""pub fn limit(x:u8)->u8 {if x > 32u8 {0u8} else {x}}
pub fn inc(x:u8)->u8 {x + 1u8}
pub fn dec(x:u8)->u8 {x - 1u8}"""}
    image = f3.HEADER + canonical([
        ["dec", [2, 2], [[1, 0], [0, 2, 0, 1], [3], [12]]],
        ["inc", [2, 2], [[1, 0], [0, 2, 0, 1], [2], [12]]],
        ["limit", [2, 2], [[1, 0], [0, 2, 0, 32], [4], [5], [0, 2, 0, 0], [8], [1, 0], [9], [12]]],
    ])
    cases = [dict(entry=name, input=[0, 255], result=[0, high], intervals=[[i, i + 31] for i in range(0, 256, 32)])
             for name, high in (("limit", 32), ("limit", 31), ("dec", 255), ("inc", 255))]
    return files, image, cases


def exercise(consumer):
    checker, work, stage, isolated = consumer
    module = stage("I7Replay")
    files, image, cases = fixture()
    request, scope = prepare(checker, files, image, cases)
    data = canonical(request)
    table = request["table"].encode("ascii")
    source, target = work / "expected.json", work / "scalar.f3"
    source.write_bytes(table)
    target.write_bytes(image)
    with phase("i7.controls", **scope):
        for path, original, reason in ((source, table, "A5 table"), (target, image, "I7 partitions")):
            changed = original.replace(b"[3]", b"[2]", 1)
            require(changed != original, "ineffective I7 control")
            try:
                path.write_bytes(changed)
                a1.replay_packet(work, isolated, module, data, reason + ": kernel rejected proof")
            finally:
                path.write_bytes(original)
    with phase("i7.replay", **scope):
        rows = a1.replay_packet(work, isolated, module, data)
        results = audit(request["queries"], rows)
        require([r["status"] for r in results] == ["proved", "refuted", "refuted", "refuted"]
                and [r["witness"] for r in results[1:]] == [
                    dict(inputs=["32"], reason="result", value="32"), dict(inputs=["0"], reason="underflow"),
                    dict(inputs=["255"], reason="overflow")], "wrong I7 boundary findings")
    require(storage.read_regular(source, len(table), "I7 source") == table
            and storage.read_regular(target, len(image), "I7 image") == image, "I7 input changed")
    print("I7 partitions " + json.dumps(dict(scope, results=results), sort_keys=True), flush=True)
